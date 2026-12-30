import io
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from . import models

MEDIA_TESTE = tempfile.mkdtemp(prefix='receitas-media-teste-')


def tearDownModule():
    shutil.rmtree(MEDIA_TESTE, ignore_errors=True)


def foto_grande_com_exif(nome='foto.jpg', tamanho=(3200, 2400), orientacao=None):
    """Foto grande, com metadados EXIF, como a de um celular."""
    imagem = Image.new('RGB', tamanho, (200, 120, 40))
    exif = Image.Exif()
    exif[271] = 'Celular de Teste'          # Make
    exif[306] = '2026:12:26 07:00:00'       # DateTime
    if orientacao:
        exif[274] = orientacao              # Orientation
    buffer = io.BytesIO()
    imagem.save(buffer, format='JPEG', quality=95, exif=exif.tobytes())
    return SimpleUploadedFile(nome, buffer.getvalue(), content_type='image/jpeg')


@override_settings(MEDIA_ROOT=MEDIA_TESTE)
class ReceitasTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.categoria = models.Categoria.objects.create(nome='Massas')
        cls.outra_categoria = models.Categoria.objects.create(nome='Saladas')
        cls.autora = User.objects.create_user('autora', password='senha-teste-123')
        cls.outra = User.objects.create_user('outra', password='senha-teste-123')
        cls.staff = User.objects.create_user(
            'patricia', password='senha-teste-123', is_staff=True)

    def criar_receita(self, titulo='Lasanha de frango', status='aprovada',
                      usuario=None, categoria=None, **extra):
        dados = {
            'titulo': titulo,
            'subtitulo': 'Receita de domingo',
            'ingredientes': 'frango\nqueijo\nmassa',
            'modo_preparo': 'Monte e asse.',
            'categoria': categoria or self.categoria,
            'usuario': usuario or self.autora,
            'imagem': 'receitas/exemplo.jpg',
            'status': status,
        }
        dados.update(extra)
        return models.Receita.objects.create(**dados)

    def dados_formulario(self, **extra):
        dados = {
            'titulo': 'Bolo de cenoura',
            'subtitulo': 'Com cobertura',
            'ingredientes': 'cenoura\nfarinha',
            'modo_preparo': 'Misture e asse.',
            'categoria': str(self.categoria.id),
            'tempo_preparo_minutos': '45',
            'porcoes': '8',
            'dificuldade': 'facil',
            'imagem': foto_grande_com_exif(),
        }
        dados.update(extra)
        return dados


class ModeracaoTests(ReceitasTestCase):
    def test_anonimo_nao_cadastra(self):
        resposta = self.client.get(reverse('receitas:createReceita'))
        self.assertEqual(resposta.status_code, 302)
        self.assertIn('login', resposta.url)

    def test_anonimo_nao_envia_receita(self):
        self.client.post(reverse('receitas:createReceita'), self.dados_formulario())
        self.assertEqual(models.Receita.objects.count(), 0)

    def test_logada_envia_e_fica_pendente_e_invisivel(self):
        self.client.force_login(self.autora)
        resposta = self.client.post(
            reverse('receitas:createReceita'), self.dados_formulario())
        self.assertRedirects(resposta, reverse('receitas:minhasReceitas'))
        receita = models.Receita.objects.get()
        self.assertEqual(receita.status, models.Receita.Status.PENDENTE)

        self.client.logout()
        self.assertNotContains(self.client.get(reverse('receitas:index')),
                               'Bolo de cenoura')
        self.assertNotContains(
            self.client.get(reverse('receitas:search'), {'q': 'cenoura'}),
            'Bolo de cenoura')
        detalhe = self.client.get(
            reverse('receitas:receita', args=[receita.id]))
        self.assertEqual(detalhe.status_code, 404)

    def test_autora_ve_a_propria_pendente(self):
        receita = self.criar_receita(status='pendente')
        self.client.force_login(self.autora)
        resposta = self.client.get(reverse('receitas:minhasReceitas'))
        self.assertContains(resposta, 'Aguardando aprovação')
        detalhe = self.client.get(reverse('receitas:receita', args=[receita.id]))
        self.assertEqual(detalhe.status_code, 200)

    def test_staff_aprova_e_receita_aparece(self):
        receita = self.criar_receita(status='pendente')
        self.client.force_login(self.staff)
        pagina = self.client.get(reverse('receitas:moderacao'))
        self.assertContains(pagina, 'Lasanha de frango')
        self.client.post(reverse('receitas:aprovarReceita', args=[receita.id]))
        receita.refresh_from_db()
        self.assertEqual(receita.status, models.Receita.Status.APROVADA)
        self.client.logout()
        self.assertContains(self.client.get(reverse('receitas:index')),
                            'Lasanha de frango')

    def test_rejeitar_pede_confirmacao_e_nao_apaga(self):
        receita = self.criar_receita(status='pendente')
        self.client.force_login(self.staff)
        confirmacao = self.client.get(
            reverse('receitas:rejeitarReceita', args=[receita.id]))
        self.assertContains(confirmacao, 'não é apagada')
        receita.refresh_from_db()
        self.assertEqual(receita.status, models.Receita.Status.PENDENTE)

        self.client.post(reverse('receitas:rejeitarReceita', args=[receita.id]))
        receita.refresh_from_db()
        self.assertEqual(receita.status, models.Receita.Status.REJEITADA)
        self.assertTrue(models.Receita.objects.filter(id=receita.id).exists())
        self.client.logout()
        self.assertNotContains(self.client.get(reverse('receitas:index')),
                               'Lasanha de frango')

    def test_quem_nao_e_staff_nao_moderacao(self):
        self.client.force_login(self.autora)
        resposta = self.client.get(reverse('receitas:moderacao'))
        self.assertEqual(resposta.status_code, 302)

    def test_edicao_da_autora_volta_para_pendente(self):
        receita = self.criar_receita(status='aprovada')
        self.client.force_login(self.autora)
        self.client.post(
            reverse('receitas:updateReceita', args=[receita.id]),
            self.dados_formulario(titulo='Lasanha nova', imagem=''))
        receita.refresh_from_db()
        self.assertEqual(receita.titulo, 'Lasanha nova')
        self.assertEqual(receita.status, models.Receita.Status.PENDENTE)

    def test_edicao_da_staff_nao_volta_para_pendente(self):
        receita = self.criar_receita(status='aprovada')
        self.client.force_login(self.staff)
        self.client.post(
            reverse('receitas:updateReceita', args=[receita.id]),
            self.dados_formulario(titulo='Lasanha corrigida', imagem=''))
        receita.refresh_from_db()
        self.assertEqual(receita.status, models.Receita.Status.APROVADA)

    def test_staff_publica_direto(self):
        self.client.force_login(self.staff)
        self.client.post(reverse('receitas:createReceita'), self.dados_formulario())
        self.assertEqual(models.Receita.objects.get().status,
                         models.Receita.Status.APROVADA)

    def test_excluir_so_por_post_e_so_autora_ou_staff(self):
        receita = self.criar_receita()
        self.client.force_login(self.autora)
        resposta = self.client.get(reverse('receitas:deleteReceita', args=[receita.id]))
        self.assertEqual(resposta.status_code, 405)
        self.client.force_login(self.outra)
        resposta = self.client.post(reverse('receitas:deleteReceita', args=[receita.id]))
        self.assertEqual(resposta.status_code, 403)
        self.assertTrue(models.Receita.objects.filter(id=receita.id).exists())


class BuscaECategoriasTests(ReceitasTestCase):
    def setUp(self):
        self.criar_receita(titulo='Salmão grelhado', ingredientes='salmão\nlimão')
        self.criar_receita(titulo='Salada grega', categoria=self.outra_categoria,
                           ingredientes='tomate\npepino')
        self.criar_receita(titulo='Escondida', status='pendente')

    def test_busca_sem_acento(self):
        resposta = self.client.get(reverse('receitas:search'), {'q': 'salmao'})
        self.assertContains(resposta, 'Salmão grelhado')
        self.assertNotContains(resposta, 'Salada grega')

    def test_busca_por_ingrediente(self):
        resposta = self.client.get(reverse('receitas:search'), {'q': 'pepino'})
        self.assertContains(resposta, 'Salada grega')

    def test_filtro_por_categoria(self):
        resposta = self.client.get(
            reverse('receitas:search'), {'categoria': 'Saladas'})
        self.assertContains(resposta, 'Salada grega')
        self.assertNotContains(resposta, 'Salmão grelhado')

    def test_busca_e_categoria_juntas(self):
        resposta = self.client.get(
            reverse('receitas:search'), {'q': 'salada', 'categoria': 'Massas'})
        self.assertContains(resposta, 'Nenhuma receita encontrada')
        self.assertContains(resposta, 'Limpar filtros')

    def test_pendente_nao_aparece_na_busca(self):
        resposta = self.client.get(reverse('receitas:search'), {'q': 'Escondida'})
        self.assertNotContains(resposta, '>Escondida<')

    def test_paginacao_preserva_busca_e_categoria(self):
        for numero in range(10):
            self.criar_receita(titulo=f'Massa numero {numero}')
        resposta = self.client.get(
            reverse('receitas:search'), {'q': 'massa', 'categoria': 'Massas'})
        self.assertContains(resposta, 'categoria=Massas')


class InformacoesRapidasTests(ReceitasTestCase):
    def test_infos_aparecem_no_cartao_e_na_receita(self):
        receita = self.criar_receita(
            tempo_preparo_minutos=90, porcoes=8, dificuldade='medio')
        cartao = self.client.get(reverse('receitas:index'))
        self.assertContains(cartao, '1 h 30 min')
        self.assertContains(cartao, 'Porções')
        detalhe = self.client.get(reverse('receitas:receita', args=[receita.id]))
        self.assertContains(detalhe, 'Dificuldade')
        self.assertContains(detalhe, 'Médio')

    def test_receita_sem_infos_nao_mostra_bloco(self):
        self.criar_receita()
        resposta = self.client.get(reverse('receitas:index'))
        self.assertNotContains(resposta, 'infos-receita')

    def test_campos_salvos_pelo_formulario(self):
        self.client.force_login(self.autora)
        self.client.post(reverse('receitas:createReceita'), self.dados_formulario())
        receita = models.Receita.objects.get()
        self.assertEqual(receita.tempo_preparo_minutos, 45)
        self.assertEqual(receita.porcoes, 8)
        self.assertEqual(receita.dificuldade, 'facil')

    def test_valor_invalido_nao_salva(self):
        self.client.force_login(self.autora)
        self.client.post(reverse('receitas:createReceita'),
                         self.dados_formulario(tempo_preparo_minutos='abc'))
        self.assertEqual(models.Receita.objects.count(), 0)


class FotoLeveTests(ReceitasTestCase):
    def test_foto_reduzida_e_sem_metadados(self):
        self.client.force_login(self.autora)
        enviada = self.dados_formulario()['imagem']
        tamanho_antes = enviada.size
        self.client.post(reverse('receitas:createReceita'), self.dados_formulario())
        receita = models.Receita.objects.get()
        with receita.imagem.open('rb') as arquivo:
            conteudo = arquivo.read()
        self.assertLess(len(conteudo), tamanho_antes)
        imagem = Image.open(io.BytesIO(conteudo))
        self.assertLessEqual(max(imagem.size), 1600)
        self.assertEqual(len(imagem.getexif()), 0)

    def test_orientacao_da_foto_e_respeitada(self):
        self.client.force_login(self.autora)
        dados = self.dados_formulario(
            imagem=foto_grande_com_exif(tamanho=(3200, 1600), orientacao=6))
        self.client.post(reverse('receitas:createReceita'), dados)
        receita = models.Receita.objects.get()
        with receita.imagem.open('rb') as arquivo:
            imagem = Image.open(io.BytesIO(arquivo.read()))
        self.assertLess(imagem.size[0], imagem.size[1])
        self.assertEqual(len(imagem.getexif()), 0)

    def test_png_com_transparencia_continua_png(self):
        buffer = io.BytesIO()
        Image.new('RGBA', (2000, 1000), (255, 0, 0, 128)).save(buffer, format='PNG')
        self.client.force_login(self.autora)
        dados = self.dados_formulario(imagem=SimpleUploadedFile(
            'transparente.png', buffer.getvalue(), content_type='image/png'))
        self.client.post(reverse('receitas:createReceita'), dados)
        receita = models.Receita.objects.get()
        self.assertTrue(receita.imagem.name.endswith('.png'))
        with receita.imagem.open('rb') as arquivo:
            imagem = Image.open(io.BytesIO(arquivo.read()))
        self.assertEqual(imagem.format, 'PNG')
        self.assertLessEqual(max(imagem.size), 1600)

    def test_arquivo_que_nao_e_imagem_e_recusado(self):
        self.client.force_login(self.autora)
        dados = self.dados_formulario(imagem=SimpleUploadedFile(
            'texto.jpg', b'isto nao e uma imagem', content_type='image/jpeg'))
        resposta = self.client.post(reverse('receitas:createReceita'), dados)
        self.assertEqual(models.Receita.objects.count(), 0)
        self.assertContains(resposta, 'não é uma imagem válida')


class MenuTests(ReceitasTestCase):
    """Menu principal: item da página atual destacado com aria-current."""

    def test_inicio_ativo_para_anonimo(self):
        resposta = self.client.get(reverse('receitas:index'))
        self.assertContains(resposta, 'menu-link menu-link-ativo')
        self.assertContains(resposta, 'aria-current="page"')
        self.assertContains(resposta, '>Início</a>')
        # Visitante vê Entrar/Criar conta, não os itens de quem está logado
        self.assertContains(resposta, '>Entrar</a>')
        self.assertContains(resposta, '>Criar conta</a>')
        self.assertNotContains(resposta, '>Moderação')

    def test_login_e_cadastro_abrem_para_anonimo(self):
        # Login/cadastro têm página própria, sem o menu principal
        for nome in ('loginUser', 'cadastroUser'):
            resposta = self.client.get(reverse('receitas:' + nome))
            self.assertEqual(resposta.status_code, 200)

    def test_cadastrar_ativo_para_staff(self):
        self.client.force_login(self.staff)
        resposta = self.client.get(reverse('receitas:createReceita'))
        self.assertContains(
            resposta,
            'class="menu-link menu-link-ativo"\n          href="%s"'
            % reverse('receitas:createReceita'))
        self.assertContains(resposta, 'aria-current="page"')
        # Saudação separada, não é link; Sair continua no menu
        self.assertContains(resposta, 'ola-usuario')
        self.assertContains(resposta, '>Sair</button>')

    def test_moderacao_ativa_com_selo_para_staff(self):
        self.criar_receita(titulo='Pendente', status='pendente')
        self.client.force_login(self.staff)
        resposta = self.client.get(reverse('receitas:moderacao'))
        self.assertContains(
            resposta,
            'class="menu-link menu-link-ativo"\n          href="%s"'
            % reverse('receitas:moderacao'))
        self.assertContains(resposta, 'selo-pendentes')

    def test_minhas_ativo_e_editar_conta_como_minhas(self):
        receita = self.criar_receita()
        self.client.force_login(self.autora)
        resposta = self.client.get(reverse('receitas:minhasReceitas'))
        self.assertContains(
            resposta,
            'class="menu-link menu-link-ativo"\n          href="%s"'
            % reverse('receitas:minhasReceitas'))
        resposta = self.client.get(
            reverse('receitas:updateReceita', args=[receita.id]))
        self.assertContains(
            resposta,
            'class="menu-link menu-link-ativo"\n          href="%s"'
            % reverse('receitas:minhasReceitas'))

    def test_chip_categoria_ativo(self):
        self.criar_receita()
        resposta = self.client.get(
            reverse('receitas:search'), {'categoria': 'Massas'})
        self.assertContains(resposta, 'chip chip-ativo')
        self.assertContains(resposta, 'aria-current="true"')



class AuditoriaUxTests(ReceitasTestCase):
    """Itens 1–15 da auditoria UX/UI aprovada em 2026-12-26."""

    def test_sem_avaliacao_falsa_e_com_acoes_no_detalhe(self):
        receita = self.criar_receita()
        resposta = self.client.get(reverse('receitas:receita', args=[receita.id]))
        self.assertNotContains(resposta, '3.7 de 5')
        self.assertNotContains(resposta, 'classificações globais')
        self.assertNotContains(resposta, 'Avalie a receita')
        for texto in ('Imprimir', 'Compartilhar', 'Modo cozinhar',
                      'Voltar às receitas'):
            self.assertContains(resposta, texto)
        # Ingredientes e passos são itens de lista de verdade
        self.assertContains(resposta, '<li>', count=7)  # menu (3) + 3 ingredientes + 1 passo
        self.assertContains(resposta, 'alt="Foto de Lasanha de frango"')

    def test_titulo_da_aba_e_open_graph(self):
        receita = self.criar_receita()
        resposta = self.client.get(reverse('receitas:receita', args=[receita.id]))
        self.assertContains(
            resposta, '<title>Lasanha de frango · Receitas para compartilhar</title>')
        self.assertContains(resposta, 'property="og:title"')
        self.assertContains(resposta, 'property="og:image"')
        self.assertContains(resposta, 'Receita de domingo')

    def test_rodape_com_contatos_reais_e_ano(self):
        resposta = self.client.get(reverse('receitas:index'))
        self.assertContains(resposta, 'mailto:patyfil@gmail.com')
        self.assertContains(resposta, 'https://wa.me/5548984260040')
        self.assertContains(resposta, 'https://www.instagram.com/laboratorio.maker/')
        # só o ícone, sem escrita; o nome fica no aria-label
        self.assertNotContains(resposta, '<span>@laboratorio.maker</span>')
        self.assertContains(
            resposta, 'aria-label="Instagram @laboratorio.maker (abre em nova aba)"')
        # crédito em duas linhas limpas, sem quebra no meio
        self.assertContains(
            resposta, '<span>Desenvolvido por Patrícia Mª de Souza</span>')
        self.assertNotContains(resposta, '· Desenvolvido')
        # três ícones na mesma linha, sem escrita
        conteudo = resposta.content.decode()
        self.assertNotIn('redes-linha', conteudo)
        self.assertNotIn('instagram-rodape', conteudo)
        self.assertLess(conteudo.index('mailto:patyfil@gmail.com'),
                        conteudo.index('https://wa.me/5548984260040'))
        self.assertLess(conteudo.index('https://wa.me/5548984260040'),
                        conteudo.index('https://www.instagram.com/laboratorio.maker/'))
        self.assertNotContains(resposta, 'seuemail@example.com')
        self.assertNotContains(resposta, 'SEU_NUMERO_DE_TELEFONE')

    def test_sem_bibliotecas_pesadas_nem_preloader(self):
        receita = self.criar_receita()
        for url in (reverse('receitas:index'),
                    reverse('receitas:receita', args=[receita.id]),
                    reverse('receitas:loginUser')):
            resposta = self.client.get(url)
            for proibido in ('bootstrap', 'jquery', 'fontawesome', 'preloader'):
                self.assertNotContains(resposta, proibido)

    def test_uma_busca_so_na_inicial(self):
        resposta = self.client.get(reverse('receitas:index'))
        self.assertContains(resposta, 'id="busca-q"', count=1)
        self.assertNotContains(resposta, 'id="search"')

    def test_cartao_foto_e_titulo_clicaveis_sem_botao_dentro_de_link(self):
        receita = self.criar_receita()
        resposta = self.client.get(reverse('receitas:index'))
        url = reverse('receitas:receita', args=[receita.id])
        self.assertContains(resposta, f'href="{url}"', count=3)  # foto, título, botão
        self.assertNotContains(resposta, '<button type="submit" class="btn-sec">')

    def test_erro_no_formulario_preserva_o_digitado(self):
        self.client.force_login(self.autora)
        dados = self.dados_formulario(tempo_preparo_minutos='abc')
        resposta = self.client.post(reverse('receitas:createReceita'), dados)
        self.assertContains(resposta, 'value="Bolo de cenoura"')
        self.assertContains(resposta, 'cenoura')
        self.assertContains(resposta, 'Misture e asse.')
        self.assertContains(resposta, 'aria-invalid="true"')
        self.assertEqual(models.Receita.objects.count(), 0)

    def test_erro_na_edicao_preserva_o_digitado(self):
        receita = self.criar_receita()
        self.client.force_login(self.autora)
        resposta = self.client.post(
            reverse('receitas:updateReceita', args=[receita.id]),
            self.dados_formulario(titulo='', imagem=''))
        self.assertContains(resposta, 'cenoura')
        receita.refresh_from_db()
        self.assertEqual(receita.titulo, 'Lasanha de frango')

    def test_formulario_guiado(self):
        self.client.force_login(self.autora)
        resposta = self.client.get(reverse('receitas:createReceita'))
        self.assertContains(resposta, 'Um ingrediente por linha')
        self.assertContains(resposta, 'Um passo por linha')
        self.assertContains(resposta, 'Enviar para aprovação')
        self.assertContains(resposta, 'id="foto-previa"')

    def test_login_com_rotulos_voltar_e_olho_focavel(self):
        resposta = self.client.get(reverse('receitas:loginUser'))
        self.assertContains(resposta, 'Voltar às receitas')
        self.assertContains(resposta, '<label class="rotulo-login" for="userInputEntrar">')
        self.assertContains(resposta, 'class="eye-button"')
        self.assertContains(resposta, reverse('receitas:password_reset'))

    def test_criar_conta_abre_cadastro_selecionado(self):
        resposta = self.client.get(reverse('receitas:cadastroUser'))
        self.assertContains(resposta, '<title>Criar conta')
        self.assertContains(resposta, 'type="checkbox" checked')
        self.assertContains(resposta, 'id="login-form" hidden')
        self.assertContains(resposta, 'id="cadastro-form">')
        self.assertContains(resposta, '>Criar conta</span>')

    def test_recuperacao_de_senha_envia_link(self):
        from django.core import mail
        User.objects.create_user('comemail', email='comemail@exemplo.com',
                                 password='Senha123')
        resposta = self.client.post(reverse('receitas:password_reset'),
                                    {'email': 'comemail@exemplo.com'})
        self.assertRedirects(resposta, reverse('receitas:password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('/recuperar-senha/', mail.outbox[0].body)

    def test_recuperacao_com_link_troca_a_senha(self):
        from django.core import mail
        usuario = User.objects.create_user(
            'comemail', email='comemail@exemplo.com', password='Senha123')
        self.client.post(reverse('receitas:password_reset'),
                         {'email': 'comemail@exemplo.com'})
        link = [linha for linha in mail.outbox[0].body.splitlines()
                if '/recuperar-senha/' in linha][0].strip()
        caminho = '/' + link.split('/', 3)[3]
        resposta = self.client.get(caminho)
        self.assertEqual(resposta.status_code, 302)  # token vai para a sessão
        resposta = self.client.post(resposta.url, {
            'new_password1': 'NovaSenha456', 'new_password2': 'NovaSenha456'})
        self.assertRedirects(resposta, reverse('receitas:password_reset_complete'))
        usuario.refresh_from_db()
        self.assertTrue(usuario.check_password('NovaSenha456'))



class SeoTests(ReceitasTestCase):
    def test_canonical_lang_e_meta_na_inicial(self):
        resposta = self.client.get(reverse('receitas:index'))
        self.assertContains(resposta, '<html lang="pt-BR">')
        self.assertContains(resposta, 'rel="canonical"')
        self.assertContains(resposta, 'name="description"')
        self.assertContains(resposta, 'property="og:title"')

    def test_json_ld_recipe_sem_avaliacao_falsa(self):
        receita = self.criar_receita(tempo_preparo_minutos=60, porcoes=8)
        resposta = self.client.get(reverse('receitas:receita', args=[receita.id]))
        self.assertContains(resposta, 'application/ld+json')
        self.assertContains(resposta, '"@type": "Recipe"')
        self.assertContains(resposta, '"totalTime": "PT60M"')
        self.assertContains(resposta, '"recipeYield": "8 porções"')
        self.assertNotContains(resposta, 'aggregateRating')

    def test_robots_e_sitemap_so_aprovadas(self):
        aprovada = self.criar_receita()
        pendente = self.criar_receita(titulo='Pendente', status='pendente')
        robots = self.client.get('/robots.txt')
        self.assertEqual(robots.status_code, 200)
        self.assertContains(robots, 'Sitemap:')
        sitemap = self.client.get('/sitemap.xml')
        self.assertEqual(sitemap.status_code, 200)
        self.assertContains(sitemap, f'/receita/{aprovada.id}/detail/')
        self.assertNotContains(sitemap, f'/receita/{pendente.id}/detail/')

    def test_verificacao_google_search_console(self):
        resposta = self.client.get('/google681d3ca840e1afef.html')
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(
            resposta.content,
            b'google-site-verification: google681d3ca840e1afef.html')

    def test_login_noindex_e_um_h1(self):
        resposta = self.client.get(reverse('receitas:loginUser'))
        self.assertContains(resposta, 'name="robots" content="noindex, nofollow"')
        self.assertContains(resposta, '<h1>', count=1)


class AvaliacaoTests(ReceitasTestCase):
    def avaliar(self, receita, nota, usuario=None):
        if usuario:
            self.client.force_login(usuario)
        return self.client.post(
            reverse('receitas:avaliarReceita', args=[receita.id]),
            {'nota': str(nota)})

    def test_visitante_nao_avalia_e_ve_convite(self):
        receita = self.criar_receita()
        resposta = self.avaliar(receita, 5)
        self.assertEqual(resposta.status_code, 302)
        self.assertIn('login', resposta.url)
        self.assertEqual(models.Avaliacao.objects.count(), 0)
        pagina = self.client.get(reverse('receitas:receita', args=[receita.id]))
        self.assertContains(pagina, 'Seja a primeira pessoa a avaliar')
        self.assertContains(pagina, 'para avaliar esta receita')
        self.assertNotContains(pagina, 'aggregateRating')

    def test_criar_trocar_e_nao_duplicar(self):
        receita = self.criar_receita()
        self.avaliar(receita, 4, usuario=self.outra)
        self.assertEqual(models.Avaliacao.objects.count(), 1)
        self.avaliar(receita, 2, usuario=self.outra)
        self.assertEqual(models.Avaliacao.objects.count(), 1)
        self.assertEqual(models.Avaliacao.objects.get().nota, 2)
        pagina = self.client.get(reverse('receitas:receita', args=[receita.id]))
        self.assertContains(pagina, 'Sua avaliação: 2 de 5')

    def test_autora_nao_avalia_propria_receita(self):
        receita = self.criar_receita()
        self.avaliar(receita, 5, usuario=self.autora)
        self.assertEqual(models.Avaliacao.objects.count(), 0)
        pagina = self.client.get(reverse('receitas:receita', args=[receita.id]))
        self.assertContains(pagina, 'Você não avalia a própria receita')
        self.assertNotContains(pagina, 'avaliacao-botao')

    def test_nota_invalida_nao_grava(self):
        receita = self.criar_receita()
        for nota in ('0', '6', 'abc', ''):
            self.avaliar(receita, nota, usuario=self.outra)
        self.assertEqual(models.Avaliacao.objects.count(), 0)

    def test_receita_nao_aprovada_nao_recebe_avaliacao(self):
        receita = self.criar_receita(status='pendente')
        resposta = self.avaliar(receita, 5, usuario=self.outra)
        self.assertEqual(resposta.status_code, 404)
        self.assertEqual(models.Avaliacao.objects.count(), 0)

    def test_media_quantidade_e_meia_estrela(self):
        receita = self.criar_receita()
        models.Avaliacao.objects.create(
            receita=receita, usuario=self.outra, nota=5)
        models.Avaliacao.objects.create(
            receita=receita, usuario=self.staff, nota=4)
        pagina = self.client.get(reverse('receitas:receita', args=[receita.id]))
        self.assertContains(pagina, '4,5')
        self.assertContains(pagina, '2 avaliações')
        self.assertContains(pagina, 'estrela-meia')
        self.assertEqual(
            receita.avaliacao_estrelas,
            ['cheia', 'cheia', 'cheia', 'cheia', 'meia'])

    def test_cartao_mostra_media_real(self):
        receita = self.criar_receita()
        models.Avaliacao.objects.create(
            receita=receita, usuario=self.outra, nota=3)
        pagina = self.client.get(reverse('receitas:index'))
        self.assertContains(pagina, 'Avaliação média 3,0 de 5, 1 avaliação')

    def test_schema_so_com_avaliacao_real(self):
        import json
        receita = self.criar_receita()
        pagina = self.client.get(reverse('receitas:receita', args=[receita.id]))
        dados = json.loads(pagina.context['dados_estruturados'])
        self.assertNotIn('aggregateRating', dados)
        models.Avaliacao.objects.create(
            receita=receita, usuario=self.outra, nota=5)
        models.Avaliacao.objects.create(
            receita=receita, usuario=self.staff, nota=4)
        pagina = self.client.get(reverse('receitas:receita', args=[receita.id]))
        dados = json.loads(pagina.context['dados_estruturados'])
        self.assertEqual(dados['aggregateRating']['ratingValue'], 4.5)
        self.assertEqual(dados['aggregateRating']['ratingCount'], 2)


class SegurancaTests(ReceitasTestCase):
    def test_titulo_com_script_nao_injeta_codigo(self):
        receita = self.criar_receita(
            titulo='Bolo</script><script>alert(1)</script>')
        pagina = self.client.get(reverse('receitas:receita', args=[receita.id]))
        conteudo = pagina.content.decode()
        self.assertNotIn('<script>alert(1)</script>', conteudo)
        self.assertIn('\\u003c/script\\u003e', conteudo)

    def test_mensagem_com_titulo_e_escapada(self):
        receita = self.criar_receita(
            titulo='<img src=x onerror=alert(1)>', status='pendente')
        self.client.force_login(self.staff)
        pagina = self.client.post(
            reverse('receitas:aprovarReceita', args=[receita.id]),
            follow=True)
        self.assertNotContains(pagina, '<img src=x onerror=alert(1)>')
        self.assertContains(pagina, '&lt;img src=x')

    def test_logout_so_por_post(self):
        self.client.force_login(self.autora)
        resposta = self.client.get(reverse('receitas:logoutUser'))
        self.assertEqual(resposta.status_code, 405)
        resposta = self.client.post(reverse('receitas:logoutUser'))
        self.assertEqual(resposta.status_code, 302)

    def test_login_freia_forca_bruta(self):
        from django.core.cache import cache
        cache.clear()
        url = reverse('receitas:loginUser')
        for _ in range(5):
            self.client.post(url, {'username': 'autora', 'password': 'errada'})
        # Mesmo com a senha certa, espera o freio passar.
        resposta = self.client.post(
            url, {'username': 'autora', 'password': 'senha-teste-123'},
            follow=True)
        self.assertContains(resposta, 'Muitas tentativas')
        cache.clear()

    def test_foto_gigante_e_recusada(self):
        from .imagem import processar_imagem
        arquivo = SimpleUploadedFile(
            'foto.jpg', b'x' * (21 * 1024 * 1024), content_type='image/jpeg')
        with self.assertRaises(ValueError):
            processar_imagem(arquivo)

    def test_headers_de_seguranca(self):
        resposta = self.client.get(reverse('receitas:index'))
        self.assertEqual(resposta.headers.get('X-Content-Type-Options'),
                         'nosniff')
        self.assertIn(resposta.headers.get('X-Frame-Options'),
                      ('DENY', 'SAMEORIGIN'))
        self.assertTrue(resposta.headers.get('Referrer-Policy'))

    def test_recuperacao_nao_revela_se_email_existe(self):
        url = reverse('receitas:password_reset')
        existe = self.client.post(url, {'email': 'ninguem@exemplo.com'})
        self.assertEqual(existe.status_code, 302)
        self.assertIn('enviado', existe.url)


class BotoesEAutoriaTests(ReceitasTestCase):
    """Botão pressionado legível, sem 'por None', sem botão WhatsApp."""

    def receita_sem_autor(self):
        return models.Receita.objects.create(
            titulo='Salada Caesar', subtitulo='Clássica',
            ingredientes='alface', modo_preparo='Monte.',
            categoria=self.outra_categoria, usuario=None,
            imagem='receitas/exemplo.jpg', status='aprovada')

    def test_sem_autor_nao_mostra_none(self):
        receita = self.receita_sem_autor()
        for url in (reverse('receitas:index'),
                    reverse('receitas:receita', args=[receita.id])):
            resposta = self.client.get(url)
            self.assertNotContains(resposta, 'por None')
            self.assertNotContains(resposta, '>None<')
            self.assertContains(resposta, 'Saladas')
        # Schema.org sem autor inventado
        detalhe = self.client.get(
            reverse('receitas:receita', args=[receita.id]))
        self.assertNotContains(detalhe, '"author"')

    def test_com_autor_mostra_autor(self):
        receita = self.criar_receita()
        detalhe = self.client.get(
            reverse('receitas:receita', args=[receita.id]))
        self.assertContains(detalhe, 'Massas · por autora')
        self.assertContains(detalhe, '"author"')

    def test_moderacao_sem_autor_sem_none(self):
        receita = self.receita_sem_autor()
        receita.status = 'pendente'
        receita.save()
        self.client.force_login(self.staff)
        resposta = self.client.get(reverse('receitas:moderacao'))
        self.assertNotContains(resposta, 'Enviada por: None')
        self.assertContains(resposta, 'Categoria: Saladas')

    def test_detalhe_sem_botao_whatsapp_mas_compartilhar_fica(self):
        receita = self.criar_receita()
        resposta = self.client.get(
            reverse('receitas:receita', args=[receita.id]))
        self.assertNotContains(resposta, 'wa.me/?text=')
        self.assertContains(resposta, 'id="botao-compartilhar"')
        self.assertContains(resposta, 'id="botao-imprimir"')
        self.assertContains(resposta, 'id="botao-cozinhar"')
        # Rodapé mantém o WhatsApp de contato da Patrícia
        self.assertContains(resposta, 'https://wa.me/5548984260040')

    def test_estados_dos_botoes_texto_legivel(self):
        from django.contrib.staticfiles import finders
        css = ''
        for nome in ('css/btn.css', 'css/melhorias.css', 'css/login.css'):
            caminho = finders.find(nome)
            self.assertTrue(caminho, nome)
            with open(caminho, encoding='utf-8') as arquivo:
                css += arquivo.read()
        # Todo botão/link-botão tem cor de texto explícita nos estados
        for seletor in ('.btn-sec:hover', '.btn-sec:active',
                        '.btn-sec:visited', '.btn-primary:active',
                        '.chip:active', '.chip-ativo:active',
                        '.menu-link:active', '.menu-link-ativo:active',
                        '.botao-voltar:active', '.pagina-botao:active',
                        '.botao-rejeitar:active', '.botao-sair:active',
                        '.avaliacao-botao:active'):
            self.assertIn(seletor, css)
        # Contraste AA dos pares usados nos estados pressionados
        def luminancia(hexa):
            canais = [int(hexa[i:i + 2], 16) / 255 for i in (0, 2, 4)]
            canais = [c / 12.92 if c <= 0.03928
                      else ((c + 0.055) / 1.055) ** 2.4 for c in canais]
            return 0.2126 * canais[0] + 0.7152 * canais[1] + 0.0722 * canais[2]

        def contraste(frente, fundo):
            l1, l2 = luminancia(frente), luminancia(fundo)
            return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)

        for frente, fundo in (('ffffff', 'ce3217'), ('ffffff', '620404'),
                              ('8D0606', 'E5DFD3'), ('58151c', 'f1aeb5'),
                              ('92400E', 'FFF4E5')):
            self.assertGreaterEqual(contraste(frente, fundo), 4.5,
                                    f'{frente} sobre {fundo}')


class MarcadorDuplicadoTests(ReceitasTestCase):
    """Texto guardado com '- '/'1. ' não duplica o marcador da lista."""

    def test_remove_marcador_inicial_sem_mexer_em_quantidade(self):
        from .views import linhas_sem_marcador
        self.assertEqual(
            linhas_sem_marcador('- Alface\n– Croutons\n• Molho\n* Queijo'),
            ['Alface', 'Croutons', 'Molho', 'Queijo'])
        self.assertEqual(
            linhas_sem_marcador('1. Lave as folhas\n2) Monte a salada'),
            ['Lave as folhas', 'Monte a salada'])
        # Quantidade no início não é marcador
        self.assertEqual(
            linhas_sem_marcador('2 ovos\n1,5 xícara de leite\n500 g de farinha'),
            ['2 ovos', '1,5 xícara de leite', '500 g de farinha'])

    def test_detalhe_e_schema_sem_marcador_duplicado(self):
        receita = self.criar_receita(
            ingredientes='- Alface\n2 ovos',
            modo_preparo='1. Lave as folhas\n2. Monte a salada')
        resposta = self.client.get(
            reverse('receitas:receita', args=[receita.id]))
        self.assertNotContains(resposta, '- Alface')
        self.assertNotContains(resposta, '1. Lave')
        self.assertContains(resposta, 'Alface')
        self.assertContains(resposta, '2 ovos')
        self.assertContains(resposta, 'Lave as folhas')
        # Conteúdo guardado não muda
        receita.refresh_from_db()
        self.assertEqual(receita.ingredientes, '- Alface\n2 ovos')


class Pagina404Tests(ReceitasTestCase):
    def test_404_amigavel(self):
        from django.test import Client, override_settings
        with override_settings(DEBUG=False):
            resposta = Client(raise_request_exception=False).get(
                '/pagina-que-nao-existe/')
        self.assertEqual(resposta.status_code, 404)
        self.assertContains(resposta, 'Página não encontrada',
                            status_code=404)
        self.assertContains(resposta, 'Ver as receitas', status_code=404)


class ImpressaoTests(ReceitasTestCase):
    """Imprimir econômico: foto pequena ou sem foto, sem checkboxes."""

    def test_opcoes_de_impressao_com_foto(self):
        receita = self.criar_receita()
        resposta = self.client.get(
            reverse('receitas:receita', args=[receita.id]))
        self.assertContains(resposta, 'id="opcoes-imprimir"')
        self.assertContains(resposta, 'Com foto pequena')
        self.assertContains(resposta, 'Sem foto')
        self.assertContains(resposta, 'aria-controls="opcoes-imprimir"')

    def test_sem_foto_imprime_direto_sem_opcoes(self):
        receita = self.criar_receita(imagem='')
        resposta = self.client.get(
            reverse('receitas:receita', args=[receita.id]))
        self.assertNotContains(resposta, 'id="opcoes-imprimir"')
        self.assertContains(resposta, 'id="botao-imprimir"')

    def test_css_impressao_compacto_sem_checkbox(self):
        from django.contrib.staticfiles import finders
        caminho = finders.find('css/melhorias.css')
        with open(caminho, encoding='utf-8') as arquivo:
            css = arquivo.read()
        impressao = css[css.rindex('@media print'):]
        # Foto pequena por padrão e opção sem foto
        self.assertIn('max-height: 200px', impressao)
        self.assertIn('body.imprimir-sem-foto', impressao)
        # Checkboxes do modo cozinhar nunca imprimem; listas com marcador
        self.assertIn('.check-cozinhar', impressao)
        self.assertIn('display: none !important', impressao)
        self.assertIn('list-style: disc !important', impressao)
        self.assertIn('list-style: decimal !important', impressao)
        self.assertIn('@page', css)


class BotoesUniformesTests(ReceitasTestCase):
    """Editar (link) e Excluir (button) com a mesma fonte/tamanho/peso."""

    def test_detalhe_logada_como_autora_editar_excluir(self):
        receita = self.criar_receita()
        self.client.force_login(self.autora)
        resposta = self.client.get(
            reverse('receitas:receita', args=[receita.id]))
        self.assertContains(resposta, '>Editar</a>')
        self.assertContains(resposta, '>Excluir</button>')
        self.assertContains(
            resposta, 'class="btn-sec btn-receita-edicao"', count=2)

    def test_css_botoes_mesma_fonte_tamanho_peso(self):
        from django.contrib.staticfiles import finders
        caminho = finders.find('css/melhorias.css')
        with open(caminho, encoding='utf-8') as arquivo:
            css = arquivo.read()
        bloco = css[css.index('/* Botões uniformes'):]
        bloco = bloco[:bloco.index('/* Impressão limpa')]
        for seletor in ('.btn-sec', '.botao-grande', '.acao-detalhe',
                        '.menu-link', '.chip', '.pagina-botao',
                        '.botao-voltar', '.botao-rejeitar'):
            self.assertIn(seletor, bloco)
        self.assertIn('font-size: 15px', bloco)
        self.assertIn('font-weight: 600', bloco)
        self.assertIn('font-family: inherit', bloco)


class ModoCozinharTests(ReceitasTestCase):
    """Sair do modo cozinhar não deixa item destacado/selecionado."""

    def test_hover_so_com_mouse_e_reset_fora_do_modo(self):
        from django.contrib.staticfiles import finders
        caminho = finders.find('css/melhorias.css')
        with open(caminho, encoding='utf-8') as arquivo:
            css = arquivo.read()
        # Hover do toque não gruda no celular (fundo creme de "selecionado")
        self.assertIn('@media (hover: hover) and (pointer: fine)', css)
        trecho = css[:css.index('label:hover')]
        self.assertIn('@media (hover: hover) and (pointer: fine)',
                      trecho[-200:])
        # Fora do modo: sem fundo, sem risco no item marcado
        self.assertIn('.lista-check label { display: inline; '
                      'cursor: default; background: transparent; }', css)
        self.assertIn('.lista-check input:checked + span {\n'
                      '    text-decoration: none;', css)

    def test_js_tira_foco_ao_sair_do_modo(self):
        from django.contrib.staticfiles import finders
        caminho = finders.find('js/script.js')
        with open(caminho, encoding='utf-8') as arquivo:
            js = arquivo.read()
        self.assertIn('document.activeElement.blur()', js)
        self.assertIn('botaoCozinhar.blur()', js)


class BotoesAcesosTests(ReceitasTestCase):
    """Nenhum botão fica aceso/selecionado depois do toque no celular."""

    def _ler(self, nome):
        from django.contrib.staticfiles import finders
        caminho = finders.find(nome)
        self.assertTrue(caminho, nome)
        with open(caminho, encoding='utf-8') as arquivo:
            return arquivo.read()

    def test_todo_hover_so_com_mouse(self):
        # Causa do botão laranja grudado: :hover fora de media de mouse.
        # Vale para menu, chips, ações, estrelas, editar/excluir,
        # moderação, minhas, formulários, login, paginação, voltar,
        # sair, busca e painel de imprimir (todos usam estas classes).
        for nome in ('css/btn.css', 'css/style.css', 'css/melhorias.css',
                     'css/login.css', 'css/upload.css'):
            css = self._ler(nome)
            for linha in css.splitlines():
                if ':hover' in linha and '{' in linha:
                    self.assertTrue(
                        linha.startswith('    '),
                        f'{nome}: hover fora da media de mouse: {linha}')

    def test_modo_cozinhar_ligado_explicito_e_desligado_normal(self):
        css = self._ler('css/melhorias.css')
        self.assertIn('#botao-cozinhar[aria-pressed="true"]', css)
        bloco = css[css.index('#botao-cozinhar[aria-pressed="true"]'):]
        self.assertIn('background-color: var(--color-sec)',
                      bloco[:bloco.index('}')])
        # Desligado não tem regra própria: volta ao .btn-sec normal
        self.assertNotIn('#botao-cozinhar[aria-pressed="false"]', css)

    def test_feedback_ao_apertar_acende_e_apaga_ao_soltar(self):
        # Imprimir/Compartilhar pareciam não responder: :active sutil.
        # Agora acende na hora enquanto aperta; :active não gruda.
        css = self._ler('css/melhorias.css')
        bloco = css[css.index('Feedback ao apertar'):]
        for seletor in ('.acao-detalhe:active', '.btn-sec:active',
                        '.chip:active', '.menu-link:active',
                        '.avaliacao-botao:active'):
            self.assertIn(seletor, bloco)
        self.assertIn('background: var(--color-sec)', bloco)
        self.assertIn('transform: scale(0.96)', bloco)
        self.assertIn('transition-duration: 0s', bloco)

    def test_foco_teclado_visivel_sem_pintar_fundo(self):
        btn = self._ler('css/btn.css')
        for seletor in ('.btn-primary:focus-visible',
                        '.btn-sec:focus-visible'):
            bloco = btn[btn.index(seletor):]
            bloco = bloco[:bloco.index('}')]
            self.assertIn('outline: 3px solid', bloco)
            self.assertNotIn('background', bloco)

    def test_js_tira_foco_so_de_toque_clique(self):
        js = self._ler('js/script.js')
        # Clique de teclado (detail 0) mantém o foco visível
        self.assertIn('if (!evento.detail) return;', js)
        self.assertIn("evento.target.closest(", js)
        for seletor in ('button', '.chip', '.menu-link', '.botao-voltar',
                        '.pagina-botao', '.avaliacao-botao', '.botao-sair'):
            self.assertIn(seletor, js)
        self.assertIn('el.blur()', js)


class ImpressaoSemPaginaVaziaTests(ReceitasTestCase):
    """Receita pequena imprime em 1 página, sem 2ª página em branco."""

    def test_print_sem_altura_residual_de_tela(self):
        from django.contrib.staticfiles import finders
        caminho = finders.find('css/melhorias.css')
        with open(caminho, encoding='utf-8') as arquivo:
            css = arquivo.read()
        impressao = css[css.index('@media print'):]
        # body/main min-height 100vh da tela não vale na impressão
        self.assertIn('min-height: 0 !important', impressao)
        self.assertIn('height: auto !important', impressao)
        self.assertIn('html, body', impressao)
        self.assertIn('main, .pagina-receita', impressao)


class CacheEstaticosTests(ReceitasTestCase):
    """Deploy tem que aparecer no celular sem limpar cache.

    Causa do botão 'aceso' que não sumia: CSS/JS com o mesmo nome de
    sempre — o navegador reusava a versão antiga do cache.
    """

    def test_estaticos_com_hash_no_nome(self):
        from django.conf import settings
        backend = settings.STORAGES['staticfiles']['BACKEND']
        self.assertEqual(backend, 'config.storage.VersionedStaticFilesStorage')

    def test_html_sempre_revalidado(self):
        resposta = self.client.get('/')
        self.assertEqual(resposta.headers.get('Cache-Control'), 'no-cache')

    def test_sem_static_com_ponto_barra(self):
        # {% static './css/x.css' %} fura o manifesto de hashes e gera
        # endereço de arquivo inexistente (site sem estilo em produção)
        import pathlib
        from django.conf import settings
        for template in pathlib.Path(settings.BASE_DIR, 'templates').rglob('*.html'):
            conteudo = template.read_text(encoding='utf-8')
            self.assertNotIn("static './", conteudo, str(template))
            self.assertNotIn('static "./', conteudo, str(template))


class MargensContaEMenuVisitanteTests(ReceitasTestCase):
    """Rótulo de senha não pode ficar sobre o campo; menu de visitante
    em três pílulas numa linha só no celular."""

    def _ler(self, nome):
        from django.contrib.staticfiles import finders
        with open(finders.find(nome), encoding='utf-8') as arquivo:
            return arquivo.read()

    def test_sem_margem_negativa_no_campo_de_senha(self):
        # margin-top: -10px puxava o campo sobre 'Senha'/'Confirmar senha'
        self.assertNotIn('margin-top: -10px', self._ler('css/login.css'))
        css = self._ler('css/melhorias.css')
        self.assertIn('.password-container { position: relative; margin: 0; }', css)

    def test_topo_login_sem_corte(self):
        # justify-content: center corta o topo quando o conteúdo é
        # mais alto que a tela (logo cortada no print dela)
        self.assertIn('justify-content: flex-start', self._ler('css/login.css'))

    def test_menu_visitante_tres_pilulas_uma_linha(self):
        resposta = self.client.get(reverse('receitas:index'))
        self.assertContains(resposta, 'menu-principal menu-visitante')
        self.client.force_login(self.autora)
        resposta = self.client.get(reverse('receitas:index'))
        self.assertNotContains(resposta, 'menu-visitante')
        css = self._ler('css/melhorias.css')
        self.assertIn('.menu-visitante ul', css)
        self.assertIn('grid-template-columns: 1fr 1fr 1fr', css)

    def test_campo_recuperar_senha_com_estilo(self):
        # Campo do Django sem classe ficava quase invisível
        css = self._ler('css/melhorias.css')
        self.assertIn('.form-cadastro input[type="email"]', css)
        self.assertIn('.form-cadastro input[type="password"]', css)
