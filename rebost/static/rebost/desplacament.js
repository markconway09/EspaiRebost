// Barra de desplaçament de la pàgina: prima i per sobre del contingut, perquè no li tregui amplada.
// Només és el dibuix (i arrossegar-lo): la roda, el teclat i el dit funcionen com sempre. L'estil és a estil.css (.desp).
// Es carrega a la capçalera, abans de pintar la pàgina, perquè la barra del navegador no hi surti un instant.
(function () {
  "use strict";
  const arrel = document.documentElement;
  arrel.classList.add("desp-propi");

  document.addEventListener("DOMContentLoaded", () => {
    const barra = document.querySelector(".barra");
    const carril = document.createElement("div");
    const polze = document.createElement("i");
    carril.className = "desp";
    carril.setAttribute("aria-hidden", "true");
    carril.appendChild(polze);
    document.body.appendChild(carril);

    let marge = 0, recorregut = 0;  // quant es pot baixar la pàgina i quant es mou el polze (px)

    function pinta() {
      marge = arrel.scrollHeight - arrel.clientHeight;
      carril.hidden = marge <= 1;
      if (carril.hidden) return;
      const llarg = carril.clientHeight;
      const mida = Math.max(48, Math.round(llarg * arrel.clientHeight / arrel.scrollHeight));
      recorregut = Math.max(0, llarg - mida);
      polze.style.height = `${mida}px`;
      polze.style.transform = `translateY(${recorregut * Math.min(1, Math.max(0, window.scrollY / marge))}px)`;
    }
    function mesura() {
      arrel.style.setProperty("--alt-barra", `${barra ? barra.offsetHeight : 0}px`);
      pinta();
    }

    window.addEventListener("scroll", pinta, { passive: true });
    window.addEventListener("resize", mesura);
    const observa = new ResizeObserver(mesura);
    observa.observe(document.body);
    if (barra) observa.observe(barra);
    mesura();

    // Arrossegar el polze; si es prem fora, el polze va on s'ha premut
    let agafat = null;  // punt del polze per on s'ha agafat
    const mou = y => {
      if (!recorregut) return;
      const dalt = y - carril.getBoundingClientRect().top - agafat;
      window.scrollTo({ top: marge * dalt / recorregut, behavior: "instant" });
    };
    carril.addEventListener("pointerdown", e => {
      if (e.button !== 0) return;
      e.preventDefault();
      const p = polze.getBoundingClientRect();
      agafat = e.target === polze ? e.clientY - p.top : p.height / 2;
      carril.setPointerCapture(e.pointerId);
      carril.classList.add("arrossegant");
      mou(e.clientY);
    });
    carril.addEventListener("pointermove", e => { if (agafat !== null) mou(e.clientY); });
    const deixa = () => { agafat = null; carril.classList.remove("arrossegant"); };
    carril.addEventListener("pointerup", deixa);
    carril.addEventListener("pointercancel", deixa);
  });
})();
