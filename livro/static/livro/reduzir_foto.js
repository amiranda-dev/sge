/* Reduz a foto da capa NO NAVEGADOR antes de enviar.
   Motivo: a Vercel recusa envios acima de ~4,5 MB, e uma foto de celular passa disso.
   O servidor reduz de novo para 600x900 ao salvar (livro/imagens.py); aqui é só para caber no envio.
   Se o navegador não conseguir (formato estranho, navegador antigo), a foto original segue como está. */
(function () {
  const LADO_MAXIMO = 1600;               // pixels do maior lado
  const QUALIDADE = 0.85;                 // JPEG
  const SEM_MEXER_ATE = 1.5 * 1024 * 1024; // fotos pequenas vão como estão

  document.querySelectorAll('input[type="file"][data-reduzir-foto]').forEach((campo) => {
    const aviso = document.createElement("div");
    aviso.className = "form-text";
    aviso.setAttribute("aria-live", "polite");
    campo.insertAdjacentElement("afterend", aviso);

    campo.addEventListener("change", async () => {
      aviso.textContent = "";
      const foto = campo.files && campo.files[0];
      if (!foto || !foto.type.startsWith("image/") || foto.size <= SEM_MEXER_ATE) return;
      try {
        const img = await createImageBitmap(foto, { imageOrientation: "from-image" }); // foto "deitada" fica em pé
        const escala = Math.min(1, LADO_MAXIMO / Math.max(img.width, img.height));
        const tela = document.createElement("canvas");
        tela.width = Math.round(img.width * escala);
        tela.height = Math.round(img.height * escala);
        tela.getContext("2d").drawImage(img, 0, 0, tela.width, tela.height);
        const blob = await new Promise((ok) => tela.toBlob(ok, "image/jpeg", QUALIDADE));
        if (!blob || blob.size >= foto.size) return;
        const nome = foto.name.replace(/\.[^.]+$/, "") + ".jpg";
        const lista = new DataTransfer();
        lista.items.add(new File([blob], nome, { type: "image/jpeg" }));
        campo.files = lista.files; // trocar por código não dispara "change" de novo
        aviso.textContent = `Foto reduzida de ${(foto.size / 1048576).toFixed(1)} MB para ${(blob.size / 1048576).toFixed(1)} MB para o envio.`;
      } catch (_) {
        // mantém a foto original; o servidor tenta reduzir ao salvar
      }
    });
  });
})();
