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
        self.assertContains(resposta, '>Sair</a>')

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
