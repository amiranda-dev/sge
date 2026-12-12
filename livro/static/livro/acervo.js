/* Acervo: troca de categoria, de situação (Todos / Disponíveis / Emprestados) e pesquisa sem
   recarregar a página inteira. Busca a página nova em segundo plano e troca só a parte dos
   livros, com um esmaecer curto. Fica mais rápido porque:
   - começa a buscar assim que o dedo toca no link (ou o mouse passa por cima);
   - guarda as páginas já abertas, que voltam na hora.
   Sem JavaScript (ou se algo falhar), os links funcionam do jeito normal, recarregando a página. */
(function () {
  const raiz = document.getElementById("acervo");
  if (!raiz || !window.fetch || !window.DOMParser || !history.pushState) return;

  const cache = new Map(); // endereço -> Promise com o HTML
  const reduzirMovimento = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function buscar(url) {
    if (!cache.has(url)) {
      const pedido = fetch(url, { credentials: "same-origin", headers: { "X-Requested-With": "fetch" } })
        .then((r) => {
          // login expirado ou erro: deixa o navegador abrir a página normalmente
          if (!r.ok || r.redirected) throw new Error("falhou");
          return r.text();
        })
        .catch((e) => { cache.delete(url); throw e; });
      cache.set(url, pedido);
    }
    return cache.get(url);
  }

  // Só os links que levam ao próprio acervo (categorias, situação, "Limpar"…).
  // "Ver detalhes" vai para outra página e não é interceptado.
  function linkDoAcervo(alvo) {
    const a = alvo && alvo.closest ? alvo.closest("a[href]") : null;
    if (!a || a.target || a.hasAttribute("download")) return null;
    if (!a.closest("#acervo, .busca-fixa")) return null;
    const url = new URL(a.href, location.href);
    return url.origin === location.origin && url.pathname === location.pathname ? url.href : null;
  }

  function aplicar(html, url) {
    const nova = new DOMParser().parseFromString(html, "text/html");
    const novoAcervo = nova.getElementById("acervo");
    if (!novoAcervo) throw new Error("página inesperada");
    const atual = document.getElementById("acervo");
    atual.replaceWith(novoAcervo);
    const busca = document.querySelector(".busca-fixa");
    const novaBusca = nova.querySelector(".busca-fixa");
    if (busca && novaBusca) busca.replaceWith(novaBusca);
    document.title = nova.title;
    if (!reduzirMovimento) {
      novoAcervo.classList.add("acervo-entrou");
      setTimeout(() => novoAcervo.classList.remove("acervo-entrou"), 300);
    }
    // Se a pessoa estava lá embaixo (ex.: tocou na categoria de um livro), sobe até a lista.
    const fixa = document.querySelector(".busca-fixa");
    const topo = novoAcervo.getBoundingClientRect().top - (fixa ? fixa.offsetHeight : 0);
    if (topo < 0) window.scrollBy({ top: topo - 8, behavior: reduzirMovimento ? "auto" : "smooth" });
    return url;
  }

  let ultimo = 0; // evita que uma resposta antiga troque a tela depois de uma mais nova
  async function ir(url, { empilhar = true } = {}) {
    const minha = ++ultimo;
    const acervo = document.getElementById("acervo");
    acervo.classList.add("acervo-carregando");
    acervo.setAttribute("aria-busy", "true");
    try {
      const html = await buscar(url);
      if (minha !== ultimo) return;
      aplicar(html, url);
      if (empilhar) history.pushState({ acervo: true }, "", url);
    } catch (_) {
      location.href = url; // plano B: recarrega do jeito normal
    }
  }

  // Clique nos links do acervo
  document.addEventListener("click", (ev) => {
    if (ev.defaultPrevented || ev.button !== 0 || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
    const url = linkDoAcervo(ev.target);
    if (!url) return;
    ev.preventDefault();
    ir(url);
  });

  // Pesquisa: monta o endereço com os campos do formulário e troca do mesmo jeito
  document.addEventListener("submit", (ev) => {
    const form = ev.target;
    if (!form.matches || !form.matches(".busca-fixa")) return;
    ev.preventDefault();
    const url = new URL(form.action || location.href, location.href);
    url.search = new URLSearchParams(new FormData(form)).toString();
    ir(url.href);
  });

  // Busca antecipada: ao tocar, passar o mouse ou focar com o teclado
  const antecipar = (ev) => {
    const url = linkDoAcervo(ev.target);
    if (url) buscar(url).catch(() => {});
  };
  document.addEventListener("touchstart", antecipar, { passive: true });
  document.addEventListener("pointerover", antecipar);
  document.addEventListener("focusin", antecipar);

  // Botão "voltar" e "avançar" do navegador
  history.replaceState({ acervo: true }, "", location.href);
  window.addEventListener("popstate", (ev) => {
    if (ev.state && ev.state.acervo) ir(location.href, { empilhar: false });
  });
})();
