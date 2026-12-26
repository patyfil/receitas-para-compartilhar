from django.contrib.staticfiles.storage import ManifestStaticFilesStorage


class VersionedStaticFilesStorage(ManifestStaticFilesStorage):
    """Estáticos com hash no nome (ex.: melhorias.a1b2c3.css).

    Sem isso o celular reutiliza o CSS/JS antigo do cache depois de um
    deploy (mesmo nome de arquivo) e a correção não aparece. Com hash,
    arquivo alterado ganha endereço novo e o navegador baixa sozinho.

    manifest_strict=False: se um arquivo não estiver no manifesto, usa o
    nome comum em vez de derrubar a página com erro 500.
    """

    manifest_strict = False

    def stored_name(self, name):
        try:
            return super().stored_name(name)
        except ValueError:
            # Sem manifesto (collectstatic ainda não rodou): nome comum
            # em vez de erro 500 na página inteira.
            return name
