// Cerca en directe per a les pantalles que filtren al servidor.
//
// Ús a la plantilla:
//   <form data-cerca-viva="#resultats"> … <input type="search" name="q"> … </form>
//   <div id="resultats"> … </div>
// Mentre s'escriu (o en canviar un desplegable o una data), es demana la mateixa pàgina
// amb els filtres i només se substitueix el bloc de resultats; el camp no perd el focus.
// Botons de filtre: <button type="button" data-camp="estat" data-valor="actius"> amb un
// <input type="hidden" name="estat"> dins el formulari.
// En prémer Retorn (o el botó), quan els resultats ja són a la pàgina, el formulari rep l'esdeveniment
// "cerca-enviada" (p. ex. per obrir la família de qui s'ha escrit el codi).
(function () {
  "use strict";

  document.querySelectorAll("form[data-cerca-viva]").forEach(form => {
    const selector = form.dataset.cercaViva;
    let temporitzador = null;
    let control = null;

    async function actualitza() {
      const parametres = new URLSearchParams(new FormData(form));
      parametres.delete("pagina");
      for (const [k, v] of [...parametres]) if (v === "") parametres.delete(k);
      const consulta = parametres.toString();
      const url = (form.getAttribute("action") || location.pathname) + (consulta ? "?" + consulta : "");
      if (control) control.abort();
      control = new AbortController();
      const actual = document.querySelector(selector);
      if (actual) actual.setAttribute("aria-busy", "true");
      try {
        const r = await fetch(url, { signal: control.signal, headers: { "X-Requested-With": "cerca-viva" } });
        if (r.redirected) return;  // p. ex. la vista redirigeix: no toquem res
        const html = await r.text();
        const nou = new DOMParser().parseFromString(html, "text/html").querySelector(selector);
        if (nou && actual) actual.replaceWith(nou);
        history.replaceState(null, "", url);
        return true;
      } catch (e) {
        if (e.name !== "AbortError" && actual) actual.removeAttribute("aria-busy");
      }
    }

    function aviat() {
      clearTimeout(temporitzador);
      temporitzador = setTimeout(actualitza, 220);
    }

    form.querySelectorAll("input[type=search], input[type=text]").forEach(c => c.addEventListener("input", aviat));
    form.querySelectorAll("select, input[type=date]").forEach(c => c.addEventListener("change", actualitza));

    form.querySelectorAll("button[data-camp]").forEach(b => b.addEventListener("click", () => {
      const camp = form.querySelector(`input[name="${b.dataset.camp}"]`);
      if (camp) camp.value = b.dataset.valor;
      form.querySelectorAll(`button[data-camp="${b.dataset.camp}"]`)
        .forEach(x => x.setAttribute("aria-pressed", x === b));
      actualitza();
    }));

    form.addEventListener("submit", async ev => {
      ev.preventDefault();
      clearTimeout(temporitzador);
      if (await actualitza()) form.dispatchEvent(new CustomEvent("cerca-enviada"));
    });
  });
})();
