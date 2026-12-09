/* Botão "Buscar pelo ISBN" do cadastro de livro.
   1) pede ao nosso servidor os dados do livro (o servidor consulta BrasilAPI, Open Library...);
   2) preenche os campos do formulário e mostra a capa encontrada.
   O bibliotecário confere e clica em Salvar. */
(function () {
  const bloco = document.getElementById("bloco-isbn");
  if (!bloco) return;

  const $ = (id) => document.getElementById(id);
  const campoIsbn = $("id_isbn");
  const botao = $("btn-buscar-isbn");
  const status = $("status-isbn");
  const caixaCapa = $("capa-isbn");
  const imgCapa = caixaCapa.querySelector("img");
  const usarCapa = $("id_usar_capa_isbn");
  const TEXTO_BOTAO = botao.textContent;

  function mostrar(msg, tipo) {
    status.textContent = msg;
    status.className = "small fw-semibold mt-1 " +
      (tipo === "erro" ? "text-danger" : tipo === "ok" ? "text-success" : tipo === "aviso" ? "text-warning-emphasis" : "text-primary");
  }

  // Escreve o valor no campo e destaca em verde o que foi preenchido automaticamente.
  function preencher(id, valor) {
    const campo = $(id);
    if (!campo || valor === undefined || valor === null || valor === "") return false;
    campo.value = valor;
    campo.classList.add("is-valid");
    return true;
  }

  function camposJaPreenchidos() {
    return ["id_nome", "id_autor", "id_editora", "id_descricao"].some((id) => $(id) && $(id).value.trim());
  }

  // Tenta as capas em ordem (Open Library, depois Google); mostra a primeira que existir.
  function mostrarCapa(urls) {
    usarCapa.checked = false;
    caixaCapa.classList.add("d-none");
    caixaCapa.classList.remove("d-flex");
    const fila = (urls || []).slice();
    function proxima() {
      const url = fila.shift();
      if (!url) { usarCapa.checked = false; return; }
      imgCapa.src = url;
    }
    imgCapa.onload = () => {         // só mostra se a capa existir de verdade
      caixaCapa.classList.remove("d-none");
      caixaCapa.classList.add("d-flex");
      usarCapa.checked = true;
    };
    imgCapa.onerror = proxima;
    proxima();
  }

  async function buscar() {
    const isbn = campoIsbn.value.replace(/[^0-9Xx]/g, "");
    if (isbn.length !== 10 && isbn.length !== 13) {
      mostrar("Digite o ISBN com 10 ou 13 dígitos (está no código de barras, começa com 978).", "erro");
      return;
    }
    if (camposJaPreenchidos() && !confirm("Substituir os dados já preenchidos pelos dados encontrados pelo ISBN?")) return;

    botao.disabled = true;
    botao.textContent = "Buscando…";
    mostrar("Consultando as bases de livros…");
    try {
      const r = await fetch(bloco.dataset.url + "?isbn=" + encodeURIComponent(isbn), { headers: { Accept: "application/json" } });
      const dados = await r.json().catch(() => ({}));
      if (!r.ok || !dados.ok) throw new Error(dados.erro || "Não foi possível buscar agora. Tente de novo.");

      const l = dados.livro;
      campoIsbn.value = l.isbn;
      preencher("id_nome", l.subtitulo ? `${l.nome}: ${l.subtitulo}` : l.nome);
      preencher("id_autor", l.autor);
      preencher("id_co_autor", l.co_autor);
      preencher("id_editora", l.editora);
      if (l.ano) preencher("id_data_publicacao", `${l.ano}-01-01`);  // as APIs só informam o ano
      preencher("id_numero_paginas", l.paginas);
      preencher("id_descricao", l.descricao);
      preencher("id_idioma", l.idioma);
      if (dados.categoria_id) preencher("id_categoria", dados.categoria_id);
      mostrarCapa(l.capas);

      let msg = `Encontrado em ${l.fontes.join(" + ")}. Confira os campos em verde e clique em Salvar.`;
      if (l.co_autor) msg += " Atenção: o coautor pode incluir tradutores.";
      if (!dados.categoria_id && l.assuntos && l.assuntos.length) msg += ` Assunto sugerido: ${l.assuntos[0]}.`;
      if (dados.ja_cadastrados.length) msg += ` Já existe exemplar com este ISBN: “${dados.ja_cadastrados[0]}” (tudo bem se for outro exemplar).`;
      mostrar(msg, dados.ja_cadastrados.length ? "aviso" : "ok");
    } catch (e) {
      mostrar(e.message, "erro");
    } finally {
      botao.disabled = false;
      botao.textContent = TEXTO_BOTAO;
    }
  }


  botao.addEventListener("click", buscar);
  // Leitor de código de barras USB "digita" o número e aperta Enter: busca em vez de salvar o formulário.
  campoIsbn.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") { ev.preventDefault(); buscar(); }
  });
  document.querySelectorAll("form input, form select, form textarea")
    .forEach((c) => c.addEventListener("input", () => c.classList.remove("is-valid")));
})();
