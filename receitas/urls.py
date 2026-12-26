from django.urls import path
from receitas import views

app_name = 'receitas'

urlpatterns = [
    path('', views.index, name="index"),
    path('search/', views.search, name='search'),

    # login
    path('login/', views.loginUser, name="loginUser"),
    # Logout
    path('logout/', views.logoutUser, name="logoutUser"),

    # User cadastro
    path('cadastroUser/', views.cadastroUser, name="cadastroUser"),

    # CRUD RECEITA
    path('receita/<int:receitaId>/detail/', views.receita, name='receita'),
    path('receita/create', views.createReceita, name='createReceita'),
    path('receita/<int:receitaId>/update/',
         views.updateReceita, name='updateReceita'),
    path('receita/<int:receitaId>/delete/',
         views.deleteReceita, name='deleteReceita'),

    # Receitas de quem está logado
    path('minhas-receitas/', views.minhasReceitas, name='minhasReceitas'),

    # Moderação (só staff)
    path('moderacao/', views.moderacao, name='moderacao'),
    path('moderacao/<int:receitaId>/aprovar/',
         views.aprovarReceita, name='aprovarReceita'),
    path('moderacao/<int:receitaId>/rejeitar/',
         views.rejeitarReceita, name='rejeitarReceita'),
]
