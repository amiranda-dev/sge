/* Lista com pesquisa: transforma cada <select data-pesquisavel="texto de ajuda"> em um campo
   em que se digita parte do nome e se escolhe na lista filtrada.

   O <select> original continua na página (escondido) e guarda o valor escolhido; por isso o
   resto da página (balcao.js) continua lendo select.value como antes. Sem JavaScript, o
   <select> comum aparece normalmente.

   A pesquisa ignora acentos e maiúsculas e aceita várias palavras em qualquer ordem
   ("assis dom" encontra "Dom Casmurro — Machado de Assis"). */
(function () {
  const MAX_ITENS = 50; // mostra no máximo 50 resultados; o resto aparece digitando mais
  const sem_acento = (t) => t.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  const avisar = (sel) => sel.dispatchEvent(new Event("change", { bubbles: true }));

  function melhorar(sel) {
    const base = sel.id || "lista";
    const opcoes = [...sel.options].filter((o) => o.value)
      .map((o) => ({ valor: o.value, texto: o.textContent.trim(), chave: sem_acento(o.textContent) }));

    const caixa = document.createElement("div");
    caixa.className = "pesq-caixa position-relative" + (sel.classList.contains("mb-3") ? " mb-3" : "");

    const entrada = document.createElement("input");
    entrada.type = "text";
    entrada.id = base + "-busca";
    entrada.className = "form-control" + (sel.classList.contains("form-select-sm") ? " form-control-sm" : "");
    entrada.placeholder = sel.dataset.pesquisavel || "Digite para pesquisar…";
    entrada.autocomplete = "off";
    entrada.spellcheck = false;
    entrada.setAttribute("role", "combobox");
    entrada.setAttribute("aria-autocomplete", "list");
    entrada.setAttribute("aria-expanded", "false");
    entrada.setAttribute("aria-controls", base + "-opcoes");

    const limpar = document.createElement("button");
    limpar.type = "button";
    limpar.className = "btn btn-sm pesq-limpar";
    limpar.setAttribute("aria-label", "Limpar a escolha");
    limpar.textContent = "×";
    limpar.hidden = true;

    const lista = document.createElement("ul");
    lista.id = base + "-opcoes";
    lista.className = "list-group pesq-lista shadow";
    lista.setAttribute("role", "listbox");
    lista.hidden = true;

    // O rótulo passa a apontar para o campo de digitação.
    const rotulo = sel.id && document.querySelector(`label[for="${sel.id}"]`);
    if (rotulo) rotulo.htmlFor = entrada.id;

    caixa.append(entrada, limpar, lista);
    sel.insertAdjacentElement("afterend", caixa);
    sel.classList.add("d-none");
    sel.tabIndex = -1;
    sel.setAttribute("aria-hidden", "true");

    let itens = [];
    let ativo = -1;

    function linhaAviso(texto) {
      const li = document.createElement("li");
      li.className = "list-group-item small text-muted py-1";
      li.textContent = texto;
      lista.append(li);
    }

    function abrir(filtro) {
      const palavras = sem_acento(filtro).split(/\s+/).filter(Boolean);
      const achados = opcoes.filter((o) => palavras.every((p) => o.chave.includes(p)));
      itens = achados.slice(0, MAX_ITENS);
      lista.replaceChildren();
      itens.forEach((o, i) => {
        const li = document.createElement("li");
        li.id = `${base}-op${i}`;
        li.className = "list-group-item list-group-item-action small py-1";
        li.setAttribute("role", "option");
        li.textContent = o.texto;
        // mousedown (e não click): escolhe antes de o campo perder o foco
        li.addEventListener("mousedown", (e) => { e.preventDefault(); escolher(o); });
        lista.append(li);
      });
      if (!achados.length) linhaAviso(opcoes.length ? "Nenhum resultado. Confira o que foi digitado." : "Lista vazia.");
      else if (achados.length > MAX_ITENS) linhaAviso(`… e mais ${achados.length - MAX_ITENS}. Continue digitando para filtrar.`);
      ativo = itens.length ? 0 : -1;
      marcar();
      lista.hidden = false;
      entrada.setAttribute("aria-expanded", "true");
    }

    function fechar() {
      lista.hidden = true;
      ativo = -1;
      entrada.setAttribute("aria-expanded", "false");
      entrada.removeAttribute("aria-activedescendant");
    }

    function marcar() {
      lista.querySelectorAll('[role="option"]').forEach((li, i) => {
        const sim = i === ativo;
        li.classList.toggle("active", sim);
        li.setAttribute("aria-selected", sim ? "true" : "false");
        if (sim) {
          entrada.setAttribute("aria-activedescendant", li.id);
          li.scrollIntoView({ block: "nearest" });
        }
      });
    }

    function escolher(o) {
      const antes = sel.value;
      sel.value = o ? o.valor : "";
      entrada.value = o ? o.texto : "";
      limpar.hidden = !o;
      fechar();
      if (sel.value !== antes) avisar(sel);
    }

    entrada.addEventListener("input", () => {
      if (sel.value) { sel.value = ""; limpar.hidden = true; avisar(sel); } // digitou de novo: desfaz a escolha
      abrir(entrada.value);
    });
    entrada.addEventListener("focus", () => {
      if (sel.value) entrada.select(); // já tem escolha: o texto fica marcado para trocar fácil
      abrir(sel.value ? "" : entrada.value);
    });
    entrada.addEventListener("click", () => { if (lista.hidden) abrir(sel.value ? "" : entrada.value); });
    entrada.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        if (lista.hidden) { abrir(sel.value ? "" : entrada.value); return; }
        if (!itens.length) return;
        ativo = e.key === "ArrowDown" ? Math.min(ativo + 1, itens.length - 1) : Math.max(ativo - 1, 0);
        marcar();
      } else if (e.key === "Enter") {
        if (!lista.hidden && ativo >= 0) { e.preventDefault(); escolher(itens[ativo]); }
      } else if (e.key === "Escape") {
        if (!lista.hidden) { e.preventDefault(); fechar(); }
      }
    });
    entrada.addEventListener("blur", () => {
      fechar();
      if (sel.value) return;
      // Saiu do campo sem escolher: se só um item combina com o texto, escolhe esse; senão, limpa.
      const palavras = sem_acento(entrada.value).split(/\s+/).filter(Boolean);
      const achados = palavras.length ? opcoes.filter((o) => palavras.every((p) => o.chave.includes(p))) : [];
      escolher(achados.length === 1 ? achados[0] : null);
    });
    limpar.addEventListener("click", () => { escolher(null); entrada.focus(); });

    // Valor que o navegador restaurou (ao voltar para a página): mostra no campo.
    const ja = opcoes.find((o) => o.valor === sel.value);
    if (ja) { entrada.value = ja.texto; limpar.hidden = false; }
  }

  document.querySelectorAll("select[data-pesquisavel]").forEach(melhorar);
})();
