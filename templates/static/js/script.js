// Receitas para compartilhar — sem bibliotecas externas.
(function () {
    'use strict';

    /* Entrar / criar conta: alterna os dois formulários */
    var switchInput = document.getElementById('log');
    var loginForm = document.getElementById('login-form');
    var cadastroForm = document.getElementById('cadastro-form');
    function toggleForm() {
        if (!switchInput || !loginForm || !cadastroForm) return;
        var cadastro = switchInput.checked;
        loginForm.hidden = cadastro;
        cadastroForm.hidden = !cadastro;
        document.title = (cadastro ? 'Criar conta' : 'Entrar') +
            ' · Receitas para compartilhar';
    }
    if (switchInput) {
        switchInput.addEventListener('change', toggleForm);
        toggleForm();
    }

    /* Regras da senha no cadastro */
    function checkPassword(input) {
        var regex = /^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)[^\W_]{6,12}$/;
        input.setCustomValidity(regex.test(input.value) ? '' :
            'A senha deve ter entre 6 e 12 caracteres, sem símbolos, ' +
            'com 1 letra maiúscula, 1 minúscula e 1 número.');
    }
    ['senhaCadastrar', 'confirmarSenha'].forEach(function (id) {
        var input = document.getElementById(id);
        if (input) input.addEventListener('input', function () { checkPassword(input); });
    });

    /* E-mail sempre em minúsculas */
    var email = document.getElementById('emailInputCadastrar');
    if (email) {
        email.addEventListener('input', function () {
            email.value = email.value.toLowerCase();
        });
    }

    /* Mostrar/ocultar senha (botão focável, com estado) */
    document.querySelectorAll('.eye-button').forEach(function (botao) {
        botao.addEventListener('click', function () {
            var input = botao.parentElement.querySelector('input');
            if (!input) return;
            var mostrar = input.type === 'password';
            input.type = mostrar ? 'text' : 'password';
            botao.setAttribute('aria-pressed', String(mostrar));
            botao.setAttribute('aria-label', mostrar ? 'Ocultar senha' : 'Mostrar senha');
            botao.querySelector('span').textContent = mostrar ? 'Ocultar' : 'Mostrar';
            input.focus();
        });
    });

    /* Foto da receita: prévia, nome do arquivo e remover */
    var fotoInput = document.getElementById('imagem');
    var fotoPrevia = document.getElementById('foto-previa');
    var fotoNome = document.getElementById('foto-nome');
    var fotoRemover = document.getElementById('foto-remover');
    if (fotoInput && fotoPrevia) {
        fotoInput.addEventListener('change', function () {
            var arquivo = fotoInput.files && fotoInput.files[0];
            if (!arquivo) return;
            var leitor = new FileReader();
            leitor.onload = function (e) {
                fotoPrevia.src = e.target.result;
                fotoPrevia.hidden = false;
            };
            leitor.readAsDataURL(arquivo);
            if (fotoNome) fotoNome.textContent = 'Foto escolhida: ' + arquivo.name;
            if (fotoRemover) fotoRemover.hidden = false;
        });
        if (fotoRemover) {
            fotoRemover.addEventListener('click', function () {
                fotoInput.value = '';
                fotoPrevia.removeAttribute('src');
                fotoPrevia.hidden = true;
                fotoRemover.hidden = true;
                if (fotoNome) fotoNome.textContent = '';
                fotoInput.focus();
            });
        }
    }

    /* Botão tocado/clicado não fica "aceso": tira o foco depois do toque.
       Clique de teclado tem detail 0 e mantém o foco visível. */
    document.addEventListener('click', function (evento) {
        if (!evento.detail) return;
        var el = evento.target.closest(
            'button, .btn-sec, .btn-terc, .btn-primary, .chip, .menu-link,' +
            ' .botao-voltar, .pagina-botao, .botao-rejeitar, .botao-sair,' +
            ' .avaliacao-botao, .foto-botao');
        if (el) setTimeout(function () { el.blur(); }, 0);
    });

    /* Imprimir a receita: com foto pequena ou sem foto (economiza tinta) */
    var botaoImprimir = document.getElementById('botao-imprimir');
    var opcoesImprimir = document.getElementById('opcoes-imprimir');
    function imprimir(semFoto) {
        document.body.classList.toggle('imprimir-sem-foto', semFoto);
        if (opcoesImprimir) opcoesImprimir.hidden = true;
        if (botaoImprimir) botaoImprimir.setAttribute('aria-expanded', 'false');
        window.print();
    }
    window.addEventListener('afterprint', function () {
        document.body.classList.remove('imprimir-sem-foto');
    });
    if (botaoImprimir) {
        botaoImprimir.addEventListener('click', function (evento) {
            if (!opcoesImprimir) { imprimir(false); return; }
            var abrir = opcoesImprimir.hidden;
            opcoesImprimir.hidden = !abrir;
            botaoImprimir.setAttribute('aria-expanded', String(abrir));
            if (abrir && !evento.detail) {
                document.getElementById('imprimir-com-foto').focus();
            }
        });
    }
    if (opcoesImprimir) {
        document.getElementById('imprimir-com-foto').addEventListener('click', function () { imprimir(false); });
        document.getElementById('imprimir-sem-foto').addEventListener('click', function () { imprimir(true); });
        document.getElementById('imprimir-cancelar').addEventListener('click', function (evento) {
            opcoesImprimir.hidden = true;
            botaoImprimir.setAttribute('aria-expanded', 'false');
            if (!evento.detail) botaoImprimir.focus();
        });
    }

    /* Compartilhar: folha do aparelho quando existe; senão copia o link */
    var botaoCompartilhar = document.getElementById('botao-compartilhar');
    var feedback = document.getElementById('compartilhar-feedback');
    if (botaoCompartilhar) {
        botaoCompartilhar.addEventListener('click', function () {
            var dados = {
                title: botaoCompartilhar.dataset.titulo,
                text: botaoCompartilhar.dataset.titulo + ' — Receitas para compartilhar',
                url: botaoCompartilhar.dataset.url
            };
            if (navigator.share) {
                navigator.share(dados).catch(function () { /* pessoa desistiu */ });
            } else if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(dados.url).then(function () {
                    if (feedback) feedback.textContent = 'Link copiado!';
                }, function () {
                    if (feedback) feedback.textContent = 'Copie o link: ' + dados.url;
                });
            } else if (feedback) {
                feedback.textContent = 'Copie o link: ' + dados.url;
            }
        });
    }

    /* Modo cozinhar: letra maior, checklist e tela acesa (Wake Lock) */
    var botaoCozinhar = document.getElementById('botao-cozinhar');
    var dica = document.getElementById('dica-cozinhar');
    var wakeLock = null;
    function pedirWakeLock() {
        if (!('wakeLock' in navigator)) return;
        navigator.wakeLock.request('screen').then(function (lock) {
            wakeLock = lock;
        }).catch(function () { /* aparelho não permitiu; segue sem */ });
    }
    function soltarWakeLock() {
        if (wakeLock) { wakeLock.release().catch(function () {}); wakeLock = null; }
    }
    if (botaoCozinhar) {
        botaoCozinhar.addEventListener('click', function (evento) {
            var ligado = document.body.classList.toggle('modo-cozinhar');
            botaoCozinhar.setAttribute('aria-pressed', String(ligado));
            botaoCozinhar.textContent = ligado ? 'Sair do modo cozinhar' : 'Modo cozinhar';
            if (dica) dica.hidden = !ligado;
            if (ligado) {
                pedirWakeLock();
            } else {
                soltarWakeLock();
                /* Sai sem nenhum destaque: tira o foco do item marcado.
                   Pelo teclado (detail 0) o foco fica no botão. */
                if (document.activeElement &&
                        document.activeElement !== botaoCozinhar) {
                    document.activeElement.blur();
                }
                if (evento.detail) botaoCozinhar.blur();
            }
        });
        document.addEventListener('visibilitychange', function () {
            if (document.visibilityState === 'visible' &&
                document.body.classList.contains('modo-cozinhar')) {
                pedirWakeLock();
            }
        });
    }
})();
