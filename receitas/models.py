from django.db import models
from django.contrib.auth.models import User

from .imagem import processar_imagem


class Categoria(models.Model):
    nome = models.CharField(max_length=255)

    class Meta:
        ordering = ['nome']

    def __str__(self):
        return self.nome


class Receita(models.Model):
    class Status(models.TextChoices):
        PENDENTE = 'pendente', 'Aguardando aprovação'
        APROVADA = 'aprovada', 'Aprovada'
        REJEITADA = 'rejeitada', 'Rejeitada'

    class Dificuldade(models.TextChoices):
        FACIL = 'facil', 'Fácil'
        MEDIO = 'medio', 'Médio'
        DIFICIL = 'dificil', 'Difícil'

    categoria = models.ForeignKey(
        Categoria, on_delete=models.CASCADE, null=True, blank=True)
    usuario = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    imagem = models.ImageField(upload_to='receitas/')
    titulo = models.CharField(max_length=255)
    subtitulo = models.CharField(max_length=255)
    ingredientes = models.TextField()
    modo_preparo = models.TextField()

    # Informações rápidas (opcionais: receitas antigas ficam sem valor,
    # nada é inventado para elas).
    tempo_preparo_minutos = models.PositiveIntegerField(
        'tempo de preparo (minutos)', null=True, blank=True)
    porcoes = models.PositiveIntegerField(
        'porções', null=True, blank=True)
    dificuldade = models.CharField(
        max_length=10, choices=Dificuldade.choices, blank=True, default='')

    # Moderação: receita nova só aparece no site depois da aprovação.
    # As receitas que já existiam foram marcadas como aprovadas na migração.
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDENTE)

    class Meta:
        ordering = ['-id']

    def __str__(self):
        return self.titulo

    @property
    def tempo_formatado(self):
        minutos = self.tempo_preparo_minutos
        if not minutos:
            return ''
        if minutos < 60:
            return f'{minutos} min'
        horas, resto = divmod(minutos, 60)
        if resto:
            return f'{horas} h {resto} min'
        return f'{horas} h'

    def save(self, *args, **kwargs):
        # Foto recém-enviada (ainda não salva no disco) é reduzida e fica
        # sem metadados antes de gravar. Fotos já existentes não são tocadas.
        if self.imagem and not getattr(self.imagem, '_committed', True):
            self.imagem = processar_imagem(self.imagem.file)
        super().save(*args, **kwargs)
