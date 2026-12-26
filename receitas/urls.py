from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy
from receitas import views

app_name = 'receitas'

urlpatterns = [
    path('', views.index, name="index"),
    path('google681d3ca840e1afef.html', views.google_verificacao,
         name='google_verificacao'),
    path('robots.txt', views.robots_txt, name='robots_txt'),
    path('sitemap.xml', views.sitemap_xml, name='sitemap_xml'),
    path('search/', views.search, name='search'),

    # login
    path('login/', views.loginUser, name="loginUser"),
    # Logout
    path('logout/', views.logoutUser, name="logoutUser"),

    # User cadastro
    path('cadastroUser/', views.cadastroUser, name="cadastroUser"),

    # Recuperação de senha (fluxo padrão do Django, telas próprias).
    # O envio depende do e-mail (SMTP) configurado no servidor;
    # sem isso o link é gerado mas não chega à caixa de entrada.
    path('recuperar-senha/', auth_views.PasswordResetView.as_view(
        template_name='receitas/senha_recuperar.html',
        email_template_name='receitas/senha_email.txt',
        subject_template_name='receitas/senha_assunto.txt',
        success_url=reverse_lazy('receitas:password_reset_done'),
    ), name='password_reset'),
    path('recuperar-senha/enviado/', auth_views.PasswordResetDoneView.as_view(
        template_name='receitas/senha_enviada.html',
    ), name='password_reset_done'),
    path('recuperar-senha/<uidb64>/<token>/',
         auth_views.PasswordResetConfirmView.as_view(
             template_name='receitas/senha_redefinir.html',
             success_url=reverse_lazy('receitas:password_reset_complete'),
         ), name='password_reset_confirm'),
    path('recuperar-senha/pronto/',
         auth_views.PasswordResetCompleteView.as_view(
             template_name='receitas/senha_pronta.html',
         ), name='password_reset_complete'),

    # CRUD RECEITA
    path('receita/<int:receitaId>/detail/', views.receita, name='receita'),
    path('receita/<int:receitaId>/avaliar/',
         views.avaliarReceita, name='avaliarReceita'),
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
