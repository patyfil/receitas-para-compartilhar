from django.core.validators import MaxValueValidator, MinValueValidator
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

    # Avaliação real: média/quantidade vêm das avaliações guardadas.
    # Nas listas, a view anota media_avaliacoes/total_avaliacoes para não
    # consultar o banco cartão a cartão; sem anotação, consulta aqui.
    @property
    def avaliacao_total(self):
        if 'total_avaliacoes' in self.__dict__:
            return self.__dict__['total_avaliacoes'] or 0
        return self.avaliacoes.count()

    @property
    def avaliacao_media(self):
        if 'media_avaliacoes' in self.__dict__:
            return self.__dict__['media_avaliacoes']
        return self.avaliacoes.aggregate(
            media=models.Avg('nota'))['media']

    @property
    def avaliacao_media_formatada(self):
        media = self.avaliacao_media
        if media is None:
            return ''
        return f'{media:.1f}'.replace('.', ',')

    @property
    def avaliacao_estrelas(self):
        """Cinco estrelas conforme a média, arredondada à meia estrela."""
        media = self.avaliacao_media or 0
        arredondada = round(media * 2) / 2
        estrelas = []
        for posicao in range(1, 6):
            if arredondada >= posicao:
                estrelas.append('cheia')
            elif arredondada >= posicao - 0.5:
                estrelas.append('meia')
            else:
                estrelas.append('vazia')
        return estrelas

    def save(self, *args, **kwargs):
        # Foto recém-enviada (ainda não salva no disco) é reduzida e fica
        # sem metadados antes de gravar. Fotos já existentes não são tocadas.
        if self.imagem and not getattr(self.imagem, '_committed', True):
            self.imagem = processar_imagem(self.imagem.file)
        super().save(*args, **kwargs)


class Avaliacao(models.Model):
    """Nota de 1 a 5 de uma pessoa para uma receita.

    Uma avaliação por usuário por receita: avaliar de novo troca a nota.
    Quem enviou a receita não avalia a própria (regra na view).
    """
    receita = models.ForeignKey(
        Receita, on_delete=models.CASCADE, related_name='avaliacoes')
    usuario = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='avaliacoes')
    nota = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)])
    criada_em = models.DateTimeField(auto_now_add=True)
    atualizada_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-atualizada_em']
        constraints = [
            models.UniqueConstraint(
                fields=['receita', 'usuario'],
                name='uma_avaliacao_por_usuario_receita'),
        ]

    def __str__(self):
        return f'{self.usuario} avaliou "{self.receita}" com {self.nota}'
