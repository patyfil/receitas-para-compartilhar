import json
import re
import unicodedata
from xml.sax.saxutils import escape as xml_escape

from django.core.cache import cache
from django.db.models import Avg, Count
from django.http import Http404, HttpResponse, HttpResponseForbidden
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST

from receitas.context_processors import menu_items
from . import models
from django.core.paginator import Paginator

from django.contrib.auth.models import User
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required, user_passes_test

from django.contrib import messages
from django.contrib.messages import constants


# Categorias padrão, usadas só se ainda não houver categoria cadastrada.
CATEGORIAS_PADRAO = ['Sobremesas', 'Sopas', 'Grelhados',
                     'Aperitivos', 'Massas', 'Saladas']


def normalizar(texto):
    """Minúsculas e sem acentos, para a busca achar 'salmao' em 'Salmão'."""
    texto = unicodedata.normalize('NFKD', str(texto or ''))
    return ''.join(c for c in texto if not unicodedata.combining(c)).lower()


# Marcador de lista que a pessoa já escreveu no texto ("- Alface", "1. Lave").
# A página já mostra marcador próprio (<ul>/<ol>), então o do texto sai na
# exibição para não duplicar ("• - Alface", "1. 1. Lave"). Quantidade no
# início ("2 ovos", "1,5 xícara") não é marcador e fica.
_MARCADOR_INICIAL = re.compile(
    r'^(?:[-–—*]\s+|•\s*|\d{1,3}\s*[.)]\s+)')


def linhas_sem_marcador(texto):
    linhas = []
    for linha in str(texto or '').splitlines():
        linha = _MARCADOR_INICIAL.sub('', linha.strip(), count=1).strip()
        if linha:
            linhas.append(linha)
    return linhas


def receitas_publicas():
    """Só receitas aprovadas aparecem para o público.

    Média e quantidade de avaliações vêm anotadas para os cartões
    mostrarem as estrelas reais sem consultar o banco um a um.
    """
    return models.Receita.objects.filter(
        status=models.Receita.Status.APROVADA).select_related(
        'categoria', 'usuario').annotate(
        media_avaliacoes=Avg('avaliacoes__nota'),
        total_avaliacoes=Count('avaliacoes'))


def filtrar_receitas(q, categoria_nome):
    receitas = list(receitas_publicas())
    if categoria_nome:
        alvo = normalizar(categoria_nome)
        receitas = [r for r in receitas
                    if r.categoria and normalizar(r.categoria.nome) == alvo]
    if q:
        termo = normalizar(q)
        receitas = [
            r for r in receitas
            if termo in normalizar(r.titulo)
            or termo in normalizar(r.subtitulo)
            or termo in normalizar(r.ingredientes)
            or (r.categoria and termo in normalizar(r.categoria.nome))
        ]
    return receitas


def contexto_lista(request, receitas, q='', categoria_nome=''):
    paginator = Paginator(receitas, 8)
    page_obj = paginator.get_page(request.GET.get('page'))
    return {
        'page_obj': page_obj,
        'menuItems': menu_items(request)['menu_items'],
        'categorias': models.Categoria.objects.all(),
        'search_value': q,
        'current_query': q,
        'categoria_atual': categoria_nome,
        'total_receitas': len(receitas),
    }


# Página inicial


def index(request):
    context = contexto_lista(request, list(receitas_publicas()))
    return render(request, 'receitas/index.html', context)


# Pesquisa de receitas (texto e/ou categoria, combináveis)


def search(request):
    q = request.GET.get('q', '').strip()
    categoria_nome = request.GET.get('categoria', '').strip()

    if not q and not categoria_nome:
        return redirect('receitas:index')

    receitas = filtrar_receitas(q, categoria_nome)
    context = contexto_lista(request, receitas, q=q, categoria_nome=categoria_nome)
    return render(request, 'receitas/index.html', context)


# Visualização de uma receita específica

def receita(request, receitaId):
    receita_unica = get_object_or_404(
        models.Receita.objects.select_related('categoria', 'usuario'), id=receitaId)

    # Receita não aprovada só é visível para quem enviou e para a moderação.
    if receita_unica.status != models.Receita.Status.APROVADA:
        if not (request.user.is_staff or request.user == receita_unica.usuario):
            raise Http404('Receita não encontrada.')

    ingredientes = linhas_sem_marcador(receita_unica.ingredientes)
    passos = linhas_sem_marcador(receita_unica.modo_preparo)
    # Schema.org Recipe só com dados reais da receita (sem avaliação inventada).
    dados_estruturados = {
        '@context': 'https://schema.org',
        '@type': 'Recipe',
        'name': receita_unica.titulo,
        'description': receita_unica.subtitulo,
        'recipeIngredient': ingredientes,
        'recipeInstructions': [
            {'@type': 'HowToStep', 'text': passo} for passo in passos],
        'url': request.build_absolute_uri(),
    }
    if receita_unica.imagem:
        dados_estruturados['image'] = [
            f'{request.scheme}://{request.get_host()}{receita_unica.imagem.url}']
    if receita_unica.categoria:
        dados_estruturados['recipeCategory'] = receita_unica.categoria.nome
    if receita_unica.usuario:
        dados_estruturados['author'] = {
            '@type': 'Person', 'name': receita_unica.usuario.username}
    if receita_unica.tempo_preparo_minutos:
        dados_estruturados['totalTime'] = f'PT{receita_unica.tempo_preparo_minutos}M'
    if receita_unica.porcoes:
        dados_estruturados['recipeYield'] = f'{receita_unica.porcoes} porções'
    # aggregateRating só com avaliação real guardada, nunca inventada.
    if receita_unica.avaliacao_total:
        dados_estruturados['aggregateRating'] = {
            '@type': 'AggregateRating',
            'ratingValue': round(receita_unica.avaliacao_media, 1),
            'ratingCount': receita_unica.avaliacao_total,
            'bestRating': 5,
            'worstRating': 1,
        }

    minha_avaliacao = None
    if request.user.is_authenticated:
        minha_avaliacao = models.Avaliacao.objects.filter(
            receita=receita_unica, usuario=request.user).first()

    # Escapa <, > e & para um título com "</script>" não quebrar a página
    # nem injetar código (XSS) pelo JSON-LD.
    dados_json = json.dumps(dados_estruturados, ensure_ascii=False).replace(
        '<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')

    context = {
        'minha_avaliacao': minha_avaliacao,
        'notas_avaliacao': range(1, 6),
        'dados_estruturados': dados_json,
        'receita': receita_unica,
        'ingredientes': ingredientes,
        'modo_preparo': passos,
        'user': request.user,
        'receita_usuario': receita_unica.usuario,
        'menuItems': menu_items(request)['menu_items'],
    }
    return render(request, 'receitas/receita.html', context)


# Avaliação com estrelas (só quem tem conta; uma por pessoa, pode trocar)

@login_required
@require_POST
def avaliarReceita(request, receitaId):
    receita = get_object_or_404(models.Receita, id=receitaId)
    if receita.status != models.Receita.Status.APROVADA:
        raise Http404('Receita não encontrada.')
    if request.user == receita.usuario:
        messages.error(request, 'Você não avalia a própria receita.')
        return redirect('receitas:receita', receitaId=receita.id)
    try:
        nota = int(request.POST.get('nota', ''))
    except ValueError:
        nota = 0
    if nota < 1 or nota > 5:
        messages.error(request, 'Escolha uma nota de 1 a 5 estrelas.')
        return redirect('receitas:receita', receitaId=receita.id)
    _, criada = models.Avaliacao.objects.update_or_create(
        receita=receita, usuario=request.user, defaults={'nota': nota})
    if criada:
        messages.success(request, f'Avaliação registrada: {nota} de 5.')
    else:
        messages.success(request, f'Avaliação atualizada: {nota} de 5.')
    return redirect('receitas:receita', receitaId=receita.id)


def ler_inteiro_opcional(request, campo, rotulo, minimo=1, maximo=None):
    """Lê um número inteiro opcional do formulário. Devolve (valor, erro)."""
    bruto = (request.POST.get(campo) or '').strip()
    if not bruto:
        return None, None
    try:
        valor = int(bruto)
    except ValueError:
        return None, f'{rotulo} precisa ser um número.'
    if valor < minimo or (maximo is not None and valor > maximo):
        return None, f'{rotulo} está fora do valor esperado.'
    return valor, None


def ler_campos_receita(request):
    """Campos comuns de cadastrar/editar. Devolve (dados, erro, campo_do_erro)."""
    tempo, erro = ler_inteiro_opcional(
        request, 'tempo_preparo_minutos', 'O tempo de preparo', maximo=10080)
    if erro:
        return None, erro, 'tempo_preparo_minutos'
    porcoes, erro = ler_inteiro_opcional(request, 'porcoes', 'As porções', maximo=1000)
    if erro:
        return None, erro, 'porcoes'
    dificuldade = (request.POST.get('dificuldade') or '').strip()
    if dificuldade and dificuldade not in models.Receita.Dificuldade.values:
        return None, 'Escolha uma dificuldade válida.', 'dificuldade'
    dados = {
        'titulo': (request.POST.get('titulo') or '').strip(),
        'subtitulo': (request.POST.get('subtitulo') or '').strip(),
        'ingredientes': request.POST.get('ingredientes') or '',
        'modo_preparo': request.POST.get('modo_preparo') or '',
        'tempo_preparo_minutos': tempo,
        'porcoes': porcoes,
        'dificuldade': dificuldade,
    }
    for campo, rotulo in (('titulo', 'o título'), ('ingredientes', 'os ingredientes'),
                          ('modo_preparo', 'o modo de preparo')):
        if not dados[campo].strip():
            return None, f'Preencha {rotulo}.', campo
    return dados, None, None


def ler_categoria(request):
    """Categoria pelo id (normal) ou pelo nome padrão. Devolve (categoria, erro)."""
    bruto = (request.POST.get('categoria') or '').strip()
    if not bruto:
        return None, 'Escolha uma categoria.'
    if bruto.isdigit():
        categoria = models.Categoria.objects.filter(id=int(bruto)).first()
        if categoria is None:
            return None, 'A categoria escolhida não existe.'
        return categoria, None
    if bruto in CATEGORIAS_PADRAO:
        categoria, _ = models.Categoria.objects.get_or_create(nome=bruto)
        return categoria, None
    return None, 'A categoria escolhida não existe.'


def valores_digitados(request):
    """O que a pessoa digitou, para o formulário não apagar tudo em caso de erro."""
    if request.method != 'POST':
        return {}
    campos = ('categoria', 'titulo', 'subtitulo', 'ingredientes', 'modo_preparo',
              'tempo_preparo_minutos', 'porcoes', 'dificuldade')
    return {campo: request.POST.get(campo, '') for campo in campos}


# Criação de uma nova receita (só com conta; entra aguardando aprovação)

@login_required
def createReceita(request):
    campo_erro = None
    if request.method == 'POST':
        dados, erro, campo_erro = ler_campos_receita(request)
        categoria, erro_categoria = (None, None) if erro else ler_categoria(request)
        if erro_categoria:
            campo_erro = 'categoria'
        imagem = request.FILES.get('imagem')

        if erro or erro_categoria:
            messages.error(request, erro or erro_categoria)
        elif not imagem:
            campo_erro = 'imagem'
            messages.error(request, 'Envie uma foto da receita.')
        else:
            nova_receita = models.Receita(
                categoria=categoria,
                usuario=request.user,
                imagem=imagem,
                # Quem modera publica direto; os demais aguardam aprovação.
                status=(models.Receita.Status.APROVADA if request.user.is_staff
                        else models.Receita.Status.PENDENTE),
                **dados,
            )
            try:
                nova_receita.save()
            except ValueError:
                campo_erro = 'imagem'
                messages.error(request, 'O arquivo enviado não é uma imagem válida.')
            else:
                if nova_receita.status == models.Receita.Status.APROVADA:
                    messages.success(request, 'Receita publicada.')
                else:
                    messages.success(
                        request,
                        'Receita enviada! Ela aparece no site depois da aprovação.')
                return redirect('receitas:minhasReceitas')

    context = {
        'categorias': models.Categoria.objects.all(),
        'categorias_padrao': CATEGORIAS_PADRAO,
        'dificuldades': models.Receita.Dificuldade.choices,
        'receita': None,
        'valores': valores_digitados(request),
        'campo_erro': campo_erro,
        'menuItems': menu_items(request)['menu_items'],
    }
    return render(request, 'receitas/cadastro.html', context)


# Receitas de quem está logado (inclui as que aguardam aprovação)

@login_required
def minhasReceitas(request):
    receitas = models.Receita.objects.filter(
        usuario=request.user).select_related('categoria')
    context = {
        'receitas': receitas,
        'menuItems': menu_items(request)['menu_items'],
    }
    return render(request, 'receitas/minhas.html', context)


# Atualização de uma receita existente

@login_required
def updateReceita(request, receitaId):
    receita = get_object_or_404(models.Receita, id=receitaId)
    categorias = models.Categoria.objects.all()

    if request.user != receita.usuario and not request.user.is_staff:
        return HttpResponseForbidden("Você não tem permissão para editar esta receita.")

    campo_erro = None
    if request.method == 'POST':
        dados, erro, campo_erro = ler_campos_receita(request)
        categoria, erro_categoria = (None, None) if erro else ler_categoria(request)
        if erro_categoria:
            campo_erro = 'categoria'
        if erro or erro_categoria:
            messages.error(request, erro or erro_categoria)
        else:
            for campo, valor in dados.items():
                setattr(receita, campo, valor)
            receita.categoria = categoria
            if 'imagem' in request.FILES:
                receita.imagem = request.FILES['imagem']
            # Edição de quem enviou volta para aprovação; a moderação edita direto.
            if not request.user.is_staff:
                receita.status = models.Receita.Status.PENDENTE
            try:
                receita.save()
            except ValueError:
                campo_erro = 'imagem'
                # Recarrega do banco: a tela mostra o digitado via 'valores',
                # sem misturar com alterações que não foram salvas.
                receita = get_object_or_404(models.Receita, id=receitaId)
                messages.error(request, 'O arquivo enviado não é uma imagem válida.')
            else:
                if request.user.is_staff:
                    messages.success(request, 'Receita salva.')
                    return redirect('receitas:receita', receitaId=receita.id)
                messages.success(
                    request,
                    'Alterações enviadas! A receita volta a aparecer depois da aprovação.')
                return redirect('receitas:minhasReceitas')

    context = {
        'receita': receita,
        'categorias': categorias,
        'categorias_padrao': CATEGORIAS_PADRAO,
        'dificuldades': models.Receita.Dificuldade.choices,
        'valores': valores_digitados(request),
        'campo_erro': campo_erro,
        'menuItems': menu_items(request)['menu_items'],
    }
    return render(request, 'receitas/editarReceita.html', context)


# Exclusão de uma receita (só por POST, com confirmação na tela)

@login_required
@require_POST
def deleteReceita(request, receitaId):
    receita = get_object_or_404(models.Receita, id=receitaId)

    if request.user != receita.usuario and not request.user.is_staff:
        return HttpResponseForbidden("Você não tem permissão para excluir esta receita.")

    receita.delete()
    messages.success(request, 'Receita excluída com sucesso.')
    return redirect('receitas:minhasReceitas')


# Moderação (só para quem é staff)

def _eh_staff(user):
    return user.is_authenticated and user.is_staff


@user_passes_test(_eh_staff, login_url='receitas:loginUser')
def moderacao(request):
    pendentes = models.Receita.objects.filter(
        status=models.Receita.Status.PENDENTE).select_related('categoria', 'usuario')
    rejeitadas = models.Receita.objects.filter(
        status=models.Receita.Status.REJEITADA).select_related('categoria', 'usuario')
    context = {
        'pendentes': pendentes,
        'rejeitadas': rejeitadas,
        'menuItems': menu_items(request)['menu_items'],
    }
    return render(request, 'receitas/moderacao.html', context)


@user_passes_test(_eh_staff, login_url='receitas:loginUser')
@require_POST
def aprovarReceita(request, receitaId):
    receita = get_object_or_404(models.Receita, id=receitaId)
    receita.status = models.Receita.Status.APROVADA
    receita.save(update_fields=['status'])
    messages.success(request, f'Receita "{receita.titulo}" aprovada e publicada.')
    return redirect('receitas:moderacao')


@user_passes_test(_eh_staff, login_url='receitas:loginUser')
def rejeitarReceita(request, receitaId):
    """Pede confirmação antes de rejeitar; rejeitar não apaga a receita."""
    receita = get_object_or_404(
        models.Receita.objects.select_related('categoria', 'usuario'), id=receitaId)
    if request.method == 'POST':
        receita.status = models.Receita.Status.REJEITADA
        receita.save(update_fields=['status'])
        messages.success(
            request,
            f'Receita "{receita.titulo}" rejeitada. Ela continua guardada, fora do site.')
        return redirect('receitas:moderacao')
    context = {
        'receita': receita,
        'menuItems': menu_items(request)['menu_items'],
    }
    return render(request, 'receitas/rejeitar.html', context)


# Página de login


# Freio simples contra força bruta no login, sem serviço externo:
# depois de 5 erros seguidos para o mesmo usuário+endereço, espera
# 15 minutos. A contagem fica no cache local do servidor.
LOGIN_MAX_ERROS = 5
LOGIN_ESPERA_SEGUNDOS = 15 * 60


def _chave_login(request, username):
    endereco = request.META.get('REMOTE_ADDR', '')
    return f'login-erros:{normalizar(username)}:{endereco}'


def loginUser(request):
    if request.method == 'POST':
        username = request.POST.get('username') or ''
        password = request.POST.get('password')
        chave = _chave_login(request, username)
        if cache.get(chave, 0) >= LOGIN_MAX_ERROS:
            messages.add_message(
                request, constants.ERROR,
                'Muitas tentativas. Aguarde 15 minutos e tente de novo.')
            return redirect('receitas:loginUser')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            cache.delete(chave)
            login(request, user)
            return redirect('receitas:index')
        erros = cache.get(chave, 0) + 1
        cache.set(chave, erros, LOGIN_ESPERA_SEGUNDOS)
        messages.add_message(request, constants.ERROR,
                             'Usuário ou senha inválidos')
        return redirect('receitas:loginUser')
    return render(request, 'receitas/login.html')

# Página de logout


@login_required
@require_POST
def logoutUser(request):
    if request.user.is_authenticated:
        logout(request)

        messages.add_message(request, constants.SUCCESS, 'Você saiu!')
    return redirect('receitas:loginUser')


# Página de cadastro de usuário
# Função para criar um usuário


def criar_usuario(username, email, password):
    try:
        user = User.objects.create_user(
            username=username,
            email=email,
            password=password
        )
        user.save()
        return user
    except Exception as e:
        print(f"Erro ao criar usuário: {str(e)}")

        return None

# Função para cadastrar um usuário


def cadastroUser(request):
    if request.method == 'GET':
        return render(request, 'receitas/login.html',
                      {'modo_cadastro': True})
    elif request.method == 'POST':
        username = request.POST.get('username')
        email = request.POST.get('email')
        password = request.POST.get('password')
        confirmPassword = request.POST.get('confirmPassword')

        if not password == confirmPassword:
            messages.add_message(request, constants.ERROR,
                                 "As senhas não são iguais")
            return redirect('receitas:cadastroUser')

        if User.objects.filter(username=username).exists():
            messages.add_message(request, constants.ERROR,
                                 'Nome de usuário já existe')
            return redirect('receitas:cadastroUser')

        user = criar_usuario(username, email, password)
        if user is not None:
            user = authenticate(request, username=username, password=password)
            if user is not None:
                login(request, user)
                return redirect('receitas:index')
        else:
            messages.add_message(request, constants.ERROR,
                                 'Erro ao criar conta')
            return redirect('receitas:cadastroUser')


# SEO: robots.txt e sitemap.xml (só receitas aprovadas)

def google_verificacao(request):
    # Arquivo de verificação do Google Search Console (conteúdo exato).
    return HttpResponse(
        'google-site-verification: google681d3ca840e1afef.html',
        content_type='text/html; charset=utf-8')

def robots_txt(request):
    linhas = [
        'User-agent: *',
        'Allow: /',
        'Disallow: /admin/',
        'Disallow: /login/',
        'Disallow: /cadastroUser/',
        'Disallow: /recuperar-senha/',
        'Disallow: /minhas-receitas/',
        'Disallow: /moderacao/',
        'Disallow: /search/',
        '',
        f"Sitemap: {request.scheme}://{request.get_host()}/sitemap.xml",
        '',
    ]
    return HttpResponse('\n'.join(linhas), content_type='text/plain; charset=utf-8')


def sitemap_xml(request):
    base = f'{request.scheme}://{request.get_host()}'
    urls = [f'{base}/']
    urls += [f'{base}/receita/{receita.id}/detail/'
             for receita in receitas_publicas()]
    itens = ''.join(
        f'<url><loc>{xml_escape(url)}</loc></url>' for url in urls)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           f'{itens}</urlset>')
    return HttpResponse(xml, content_type='application/xml; charset=utf-8')
