import unicodedata

from django.http import Http404, HttpResponseForbidden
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


def receitas_publicas():
    """Só receitas aprovadas aparecem para o público."""
    return models.Receita.objects.filter(
        status=models.Receita.Status.APROVADA).select_related('categoria', 'usuario')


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

    context = {
        'receita': receita_unica,
        'ingredientes': receita_unica.ingredientes.split('\n'),
        'modo_preparo': receita_unica.modo_preparo.split('\n'),
        'user': request.user,
        'receita_usuario': receita_unica.usuario,
        'menuItems': menu_items(request)['menu_items'],
    }
    return render(request, 'receitas/receita.html', context)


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
    """Campos comuns de cadastrar/editar. Devolve (dados, erro)."""
    tempo, erro = ler_inteiro_opcional(
        request, 'tempo_preparo_minutos', 'O tempo de preparo', maximo=10080)
    if erro:
        return None, erro
    porcoes, erro = ler_inteiro_opcional(request, 'porcoes', 'As porções', maximo=1000)
    if erro:
        return None, erro
    dificuldade = (request.POST.get('dificuldade') or '').strip()
    if dificuldade and dificuldade not in models.Receita.Dificuldade.values:
        return None, 'Escolha uma dificuldade válida.'
    dados = {
        'titulo': (request.POST.get('titulo') or '').strip(),
        'subtitulo': (request.POST.get('subtitulo') or '').strip(),
        'ingredientes': request.POST.get('ingredientes') or '',
        'modo_preparo': request.POST.get('modo_preparo') or '',
        'tempo_preparo_minutos': tempo,
        'porcoes': porcoes,
        'dificuldade': dificuldade,
    }
    if not dados['titulo'] or not dados['ingredientes'].strip() \
            or not dados['modo_preparo'].strip():
        return None, 'Preencha o título, os ingredientes e o modo de preparo.'
    return dados, None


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


# Criação de uma nova receita (só com conta; entra aguardando aprovação)

@login_required
def createReceita(request):
    if request.method == 'POST':
        dados, erro = ler_campos_receita(request)
        categoria, erro_categoria = (None, None) if erro else ler_categoria(request)
        imagem = request.FILES.get('imagem')

        if erro or erro_categoria:
            messages.error(request, erro or erro_categoria)
        elif not imagem:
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

    if request.method == 'POST':
        dados, erro = ler_campos_receita(request)
        categoria, erro_categoria = (None, None) if erro else ler_categoria(request)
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


def loginUser(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            return redirect('receitas:index')
        else:
            messages.add_message(request, constants.ERROR,
                                 'Usuário ou senha inválidos')
            return redirect('receitas:loginUser')
    return render(request, 'receitas/login.html')

# Página de logout


@login_required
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
        return render(request, 'receitas/login.html')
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
