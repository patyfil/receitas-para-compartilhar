from django.contrib import admin
from . import models


@admin.register(models.Receita)
class ReceitaAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'titulo', 'categoria', 'usuario', 'status',
        'tempo_preparo_minutos', 'porcoes', 'dificuldade',
    )
    list_display_links = ('id', 'titulo')
    list_filter = ('status', 'categoria', 'dificuldade')
    search_fields = ('titulo', 'usuario__username')
    list_per_page = 20
    actions = ('aprovar_receitas', 'rejeitar_receitas')

    @admin.action(description='Aprovar receitas selecionadas')
    def aprovar_receitas(self, request, queryset):
        total = queryset.update(status=models.Receita.Status.APROVADA)
        self.message_user(request, f'{total} receita(s) aprovada(s).')

    @admin.action(description='Rejeitar receitas selecionadas')
    def rejeitar_receitas(self, request, queryset):
        total = queryset.update(status=models.Receita.Status.REJEITADA)
        self.message_user(request, f'{total} receita(s) rejeitada(s).')


@admin.register(models.Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ('id', 'nome')
    search_fields = ('nome',)


@admin.register(models.Avaliacao)
class AvaliacaoAdmin(admin.ModelAdmin):
    list_display = ('id', 'receita', 'usuario', 'nota', 'atualizada_em')
    list_filter = ('nota',)
    search_fields = ('receita__titulo', 'usuario__username')
    list_per_page = 20
