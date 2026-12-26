from .models import Categoria, Receita


def menu_items(request):
    categorias = Categoria.objects.all()
    menu_items = [
        {'text': 'Todas as receitas', 'query': ''},
    ]

    for categoria in categorias:
        menu_items.append({'text': categoria.nome, 'query': categoria.nome})

    pendentes = 0
    user = getattr(request, 'user', None)
    if user is not None and user.is_authenticated and user.is_staff:
        pendentes = Receita.objects.filter(
            status=Receita.Status.PENDENTE).count()

    return {'menu_items': menu_items, 'receitas_pendentes': pendentes}
