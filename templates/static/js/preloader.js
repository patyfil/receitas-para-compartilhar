// Esconde a tela de carregamento sem depender de biblioteca externa:
// se o jQuery (CDN) falhar, o site não fica preso na tela branca.
(function () {
    'use strict';

    function esconderPreloader() {
        var preloader = document.getElementById('preloader');
        if (!preloader) {
            return;
        }
        preloader.style.transition = 'opacity 0.4s ease';
        preloader.style.opacity = '0';
        setTimeout(function () {
            preloader.remove();
        }, 450);
    }

    if (document.readyState === 'complete') {
        esconderPreloader();
    } else {
        window.addEventListener('load', esconderPreloader);
        // Segurança: nunca deixar a tela de carregamento mais de 2,5 segundos.
        setTimeout(esconderPreloader, 2500);
    }
})();
