// Pantalla de tenda: el voluntari acompanya l'habitatge i marca els productes.
// El servidor és qui decideix. L'estoc i el màxim per habitatge només són un avís, si no és que
// Tauler › Tenda i límits diu que s'han de fer complir (dades.limitar_estoc i dades.limitar_maxim).
(function () {
  "use strict";

  const dades = JSON.parse(document.getElementById("dades-botiga").textContent);
  const productes = dades.productes;
  const perId = new Map(productes.map(p => [p.id, p]));
  const categories = new Map(dades.categories.map(c => [c.codi, c]));
  let cistella = dades.cistella;
  const POC_ESTOC = dades.avis_poc_estoc ?? 5;

  // Els punts poden tenir decimals (1,5): es mostren amb coma i sense zeros sobrers
  const fp = n => Number(n || 0).toLocaleString("ca-ES", { maximumFractionDigits: 2 });

  // Què es mostra al panell: "habituals", "categoria" o "cerca"
  let mode = productes.some(p => p.habitual > 0) ? "habituals" : "categoria";
  let categoriaActual = mode === "categoria" ? dades.categories[0]?.codi : null;
  let textCerca = "";
  let darrerCanvi = null;
  let ocupat = false;

  const $ = id => document.getElementById(id);
  const camp = $("codi");

  // Text sense accents ni majúscules, per cercar "llenties" i trobar "LLENTÍES"
  const norm = s => (s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  productes.forEach(p => { p._text = norm(`${p.codi} ${p.barres} ${p.nom} ${p.unitat}`); });

  const aCistella = id => {
    const l = cistella.linies.find(l => l.producte === id);
    return l ? l.quantitat : 0;
  };

  // ---------- Avisos ----------
  let temporitzador = null;
  // tipus: "ok" (verd, breu), "avis" (taronja, recordatori) o res (vermell, error)
  function avisa(text, tipus) {
    const el = $("avis");
    el.textContent = text;
    el.className = "avis-flotant visible" + (tipus ? " " + tipus : "");
    clearTimeout(temporitzador);
    temporitzador = setTimeout(() => (el.className = "avis-flotant"), tipus === "ok" ? 1600 : 5000);
    if (tipus !== "ok" && navigator.vibrate) navigator.vibrate(tipus === "avis" ? [80, 60, 80] : 200);
  }

  // ---------- Servidor ----------
  async function envia(cos) {
    if (ocupat) return null;
    ocupat = true;
    try {
      const r = await fetch(window.URL_QUANTITAT, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": window.CSRF },
        body: JSON.stringify(cos),
      });
      let resposta;
      try { resposta = await r.json(); } catch (e) { resposta = { ok: false, error: "Resposta inesperada del servidor." }; }
      if (resposta.cistella) cistella = resposta.cistella;
      if (resposta.ok) {
        darrerCanvi = resposta.producte;
        if (resposta.avisos && resposta.avisos.length) avisa("⚠ " + resposta.avisos.join(" "), "avis");
      } else avisa(resposta.error || "No s'ha pogut desar.");
      return resposta;
    } catch (e) {
      avisa("No hi ha connexió amb el servidor. Comproveu el WiFi i torneu-ho a provar.");
      return null;
    } finally {
      ocupat = false;
      pinta();
    }
  }

  function afegeix(p, n) {
    if (n > 0 && p.avisos.length && aCistella(p.id) === 0 && dades.bloquejar_no_aptes) {
      avisa(`No es pot afegir: ${p.avisos.join(", ")}.`);
      return Promise.resolve(null);
    }
    if (n > 0 && p.avisos.length && aCistella(p.id) === 0 &&
        !confirm(`Atenció: ${p.avisos.join(", ")}.\nVoleu afegir-lo igualment?`)) return Promise.resolve(null);
    return envia({ producte: p.id, suma: n });
  }

  // Unitats que encara es poden afegir d'un producte i què ho limita: els punts i, si es fan complir,
  // l'estoc i el màxim. Si l'estoc no es fa complir i el programa diu que no en queda però n'hi ha al
  // prestatge, l'estoc quedarà en negatiu i el producte es marcarà per recomptar.
  function limitDe(p) {
    const q = aCistella(p.id);
    const limits = [{ espai: Infinity, motiu: null }];
    if (dades.limitar_maxim && p.maxim !== null) limits.push({ espai: p.maxim - p.agafades - q, motiu: "maxim" });
    if (dades.limitar_estoc) limits.push({ espai: p.estoc - q, motiu: "estoc" });
    if (p.punts > 0) limits.push({ espai: Math.floor(cistella.punts_restants / p.punts + 1e-9), motiu: "punts" });
    limits.forEach(l => { l.espai = Math.max(0, l.espai); });
    return limits.reduce((a, b) => (b.espai < a.espai ? b : a));
  }
  const espaiDe = p => limitDe(p).espai;

  // Unitats per sobre del màxim per habitatge (0 si no el supera o no en té)
  function excesDe(p, q = aCistella(p.id)) {
    if (!p || p.maxim === null || q === 0) return 0;
    return Math.max(0, p.agafades + q - p.maxim);
  }

  // ---------- Llistes a mostrar ----------
  function coincidencies(text) {
    const paraules = norm(text).split(/\s+/).filter(Boolean);
    return productes
      .filter(p => paraules.every(w => p._text.includes(w)))
      .sort((a, b) => {
        const ca = norm(a.codi).startsWith(paraules[0]) ? 0 : 1;
        const cb = norm(b.codi).startsWith(paraules[0]) ? 0 : 1;
        return ca - cb || b.habitual - a.habitual || a.codi.localeCompare(b.codi);
      });
  }

  function llistaActual() {
    if (mode === "cerca") return coincidencies(textCerca);
    if (mode === "habituals") {
      return productes.filter(p => p.habitual > 0)
        .sort((a, b) => b.habitual - a.habitual || a.codi.localeCompare(b.codi)).slice(0, 16);
    }
    return productes.filter(p => p.categoria === categoriaActual);
  }

  // ---------- Pintar ----------
  function pintaCategories() {
    const cont = $("categories");
    cont.innerHTML = "";
    const perCat = {};
    cistella.linies.forEach(l => { perCat[l.categoria] = (perCat[l.categoria] || 0) + l.quantitat; });

    if (productes.some(p => p.habitual > 0)) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "cat habituals" + (mode === "habituals" ? " actiu" : "");
      b.innerHTML = "★<small>Habituals</small>";
      b.onclick = () => { netejaCerca(); mode = "habituals"; pinta(); };
      cont.appendChild(b);
    }
    for (const c of dades.categories) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "cat" + (mode === "categoria" && c.codi === categoriaActual ? " actiu" : "");
      b.style.background = c.color;
      b.innerHTML = `<span class="c-codi"></span><small></small>`;
      b.querySelector(".c-codi").textContent = c.codi;
      b.querySelector("small").textContent = c.nom;
      if (perCat[c.codi]) {
        const n = document.createElement("span");
        n.className = "insignia";
        n.textContent = perCat[c.codi];
        n.setAttribute("aria-label", `${perCat[c.codi]} a la cistella`);
        b.appendChild(n);
      }
      b.onclick = () => triaCategoria(c.codi);
      cont.appendChild(b);
    }
  }

  function filaProducte(p) {
    const q = aCistella(p.id);
    const { espai, motiu } = limitDe(p);
    const fila = document.createElement("div");
    fila.className = "prod" + (q > 0 ? " a-cistella" : "") + (q === 0 && espai === 0 ? " bloquejat" : "") +
                     (excesDe(p, q) > 0 ? " supera" : "") +
                     (p.id === darrerCanvi ? " destacat" : "");
    fila.dataset.id = p.id;

    // Una sola frase clara de l'estat, en lloc de dades tècniques
    let estat, to;
    const restenMax = p.maxim !== null ? p.maxim - p.agafades - q : null;
    const toMax = dades.limitar_maxim ? "perill" : "avis";
    if (espai === 0 && motiu === "punts") { estat = "No té prou punts"; to = "perill"; }
    else if (p.maxim === 0) { estat = "No correspon a aquest habitatge"; to = toMax; }
    else if (restenMax !== null && restenMax < 0) { estat = `Supera el màxim (${p.maxim})`; to = toMax; }
    else if (restenMax === 0) { estat = `Ja té el màxim (${p.maxim})`; to = toMax; }
    else if (restenMax !== null) {
      estat = `${dades.limitar_maxim ? "Màxim" : "Màxim recomanat"}: ${espai ? Math.min(espai, restenMax) : restenMax} més`;
      to = "ok";
    }
    else { estat = "Sense límit"; to = "ok"; }
    const queden = p.estoc - q;
    const sensEstoc = dades.limitar_estoc && queden <= 0;
    const avisEstoc = sensEstoc ? (q === 0 ? "No en queda" : queden < 0 ? `Supera l'estoc (${p.estoc})` : "No en queden més")
      : queden < 0 ? `Estoc en negatiu (${queden}): es marcarà per recomptar`
      : queden === 0 ? (q === 0 ? "El programa diu que no en queda" : "Segons el programa, no en queden més")
      : queden <= POC_ESTOC ? `Només en queden ${queden}` : "";

    fila.innerHTML = `
      <div class="info-prod">
        <div class="t"><span class="nom"></span><span class="unitat"></span></div>
        <div class="info"></div>
        <div class="avisos"></div>
      </div>
      <div class="comptador">
        <button type="button" class="menys" aria-label="Treure'n un">−</button>
        <output aria-live="polite">${q}</output>
        <button type="button" class="mes" aria-label="Afegir-ne un">+</button>
      </div>`;
    fila.querySelector(".nom").textContent = p.nom;
    fila.querySelector(".unitat").textContent = ` · ${p.unitat}`;
    const info = fila.querySelector(".info");
    const afegeixSpan = (classe, text) => {
      const s = document.createElement("span");
      s.className = classe;
      s.textContent = text;
      info.appendChild(s);
    };
    afegeixSpan("punts-prod", `${fp(p.punts)} punts`);
    if (!(sensEstoc && to === "ok")) afegeixSpan(`estat-prod ${to}`, estat);  // si no en queda, no diu quants més en pot agafar
    if (avisEstoc) afegeixSpan(`estat-prod ${sensEstoc ? "perill" : "avis"}`, avisEstoc);
    if (p.habitual > 0 && mode !== "habituals") afegeixSpan("estat neutre", "★ habitual");
    afegeixSpan("codi-prod", p.codi);
    const av = fila.querySelector(".avisos");
    for (const a of p.avisos) {
      const s = document.createElement("span");
      s.className = "estat perill";
      s.textContent = "⚠ " + a;
      av.appendChild(s);
    }
    const menys = fila.querySelector(".menys");
    const mes = fila.querySelector(".mes");
    menys.disabled = q === 0;
    mes.disabled = espai === 0;
    menys.onclick = () => envia({ producte: p.id, suma: -1 });
    mes.onclick = () => afegeix(p, 1);
    return fila;
  }

  function pintaProductes() {
    const cont = $("productes");
    const llista = llistaActual();
    if (mode === "cerca") {
      $("titol-panell").textContent = `Resultats per «${textCerca}»`;
      $("sub-panell").textContent = llista.length === 1 ? "Premeu Retorn per afegir-lo"
        : `${llista.length} productes`;
    } else if (mode === "habituals") {
      $("titol-panell").textContent = "★ Habituals d'aquest habitatge";
      $("sub-panell").textContent = "Els que s'emporta més sovint";
    } else {
      const c = categories.get(categoriaActual);
      $("titol-panell").textContent = c ? `${c.codi} · ${c.nom}` : "";
      $("sub-panell").textContent = `${llista.length} productes`;
    }
    cont.innerHTML = "";
    if (!llista.length) {
      const p = document.createElement("p");
      p.className = "buit";
      p.textContent = mode === "cerca" ? `No hi ha cap producte que coincideixi amb «${textCerca}».`
        : "No hi ha productes aquí.";
      cont.appendChild(p);
      return;
    }
    llista.forEach(p => cont.appendChild(filaProducte(p)));
  }

  function pintaCistella() {
    const ul = $("cistella");
    ul.innerHTML = "";
    if (!cistella.linies.length) {
      ul.innerHTML = '<li class="buit">Encara no hi ha cap producte.<br>Toqueu <b>+</b> o llegiu un codi.</li>';
    }
    for (const l of cistella.linies) {
      const p = perId.get(l.producte);
      const li = document.createElement("li");
      if (l.producte === darrerCanvi) li.className = "destacat";
      li.innerHTML = `
        <button type="button" class="nom-linia"></button>
        <span class="mini-comptador">
          <button type="button" class="menys" aria-label="Treure'n un">−</button>
          <b></b>
          <button type="button" class="mes" aria-label="Afegir-ne un">+</button>
        </span>
        <span class="punts-linia"></span>`;
      const nom = li.querySelector(".nom-linia");
      nom.textContent = l.nom;
      const u = document.createElement("small");
      u.textContent = l.unitat;
      nom.appendChild(u);
      if (excesDe(p, l.quantitat) > 0) {
        li.classList.add("supera");
        const s = document.createElement("small");
        s.className = "supera-max";
        s.textContent = p.maxim === 0 ? "⚠ No correspon a aquest habitatge" : `⚠ Supera el màxim (${p.maxim})`;
        nom.appendChild(s);
      }
      nom.onclick = () => { if (p) { netejaCerca(); triaCategoria(p.categoria, p.id); } };
      li.querySelector("b").textContent = l.quantitat;
      li.querySelector(".punts-linia").textContent = fp(l.punts);
      li.querySelector(".menys").onclick = () => envia({ producte: l.producte, suma: -1 });
      const mes = li.querySelector(".mes");
      mes.disabled = !p || espaiDe(p) === 0;
      mes.onclick = () => p && afegeix(p, 1);
      ul.appendChild(li);
    }

    $("unitats").textContent = `${cistella.unitats} unitats`;
    $("total-punts").textContent = `${fp(cistella.punts_cistella)} punts`;
    $("punts-disponibles").textContent = fp(cistella.punts_disponibles);
    $("punts-cistella").textContent = fp(cistella.punts_cistella);
    $("punts-restants").textContent = fp(cistella.punts_restants);
    $("barra-unitats").textContent = cistella.unitats;
    $("barra-punts-txt").textContent = fp(cistella.punts_cistella);

    const percent = cistella.punts_disponibles > 0
      ? Math.min(100, Math.round(cistella.punts_cistella * 100 / cistella.punts_disponibles)) : 100;
    $("barra-punts-i").style.width = percent + "%";
    $("barra-punts").setAttribute("aria-valuenow", percent);
    const restants = cistella.punts_restants;
    const nivell = restants <= 0 ? "zero" : restants < cistella.punts_disponibles * 0.15 ? "baix" : "";
    $("m-restants").className = nivell;
    $("barra-punts").className = "nivell punts gruixut " + nivell;

    const buida = cistella.linies.length === 0;
    $("boto-finalitzar").disabled = buida;
    $("barra-finalitzar").disabled = buida;
  }

  function pinta() {
    pintaCategories();
    pintaProductes();
    pintaCistella();
  }

  function triaCategoria(codi, idDestacat) {
    mode = "categoria";
    categoriaActual = codi;
    if (idDestacat) darrerCanvi = idDestacat;
    pinta();
    if (idDestacat) {
      const f = document.querySelector(`.prod[data-id="${idDestacat}"]`);
      if (f) f.scrollIntoView({ block: "center", behavior: "smooth" });
    }
  }

  // ---------- Cerca en directe i lector de codis ----------
  let modeAnterior = { mode, categoriaActual };
  function netejaCerca() {
    camp.value = "";
    textCerca = "";
    $("netejar").hidden = true;
    if (mode === "cerca") { mode = modeAnterior.mode; categoriaActual = modeAnterior.categoriaActual; }
  }

  camp.addEventListener("input", () => {
    const text = camp.value.trim();
    $("netejar").hidden = !camp.value;
    if (!text) { netejaCerca(); pinta(); return; }
    if (mode !== "cerca") modeAnterior = { mode, categoriaActual };
    const canviaMode = mode !== "cerca";
    mode = "cerca";
    textCerca = text;
    if (canviaMode) pintaCategories();
    pintaProductes();
  });

  $("netejar").addEventListener("click", () => { netejaCerca(); pinta(); camp.focus(); });

  $("form-codi").addEventListener("submit", async ev => {
    ev.preventDefault();
    const text = camp.value.trim();
    if (!text) return;
    const t = norm(text);

    // Codi de prestatgeria → obre la categoria
    const cat = dades.categories.find(c => norm(c.codi) === t);
    if (cat) { netejaCerca(); triaCategoria(cat.codi); camp.focus(); return; }

    // Codi exacte de producte (pistola) o un sol resultat → s'afegeix 1
    let p = productes.find(x => norm(x.barres) === t || norm(x.codi) === t);
    if (!p) {
      const r = coincidencies(text);
      if (r.length === 1) p = r[0];
    }
    if (!p && (dades.amagats || []).some(c => norm(c) === t)) {
      // Amagat perquè el màxim és 0 per a aquest habitatge (opció «amagar» del tauler)
      avisa("Aquest producte no correspon a aquest habitatge (per la seva mida).");
      return;
    }
    if (!p) {
      avisa(`Hi ha ${coincidencies(text).length} productes que coincideixen: trieu-ne un de la llista.`);
      return;
    }
    netejaCerca();
    const r = await afegeix(p, 1);
    if (r && r.ok && !(r.avisos && r.avisos.length)) avisa(`+1 ${p.nom} (${p.unitat})`, "ok");
    camp.focus();
  });

  // ---------- Finalitzar ----------
  const dialeg = $("dialeg-finalitzar");
  function obreFinalitzar() {
    if (!cistella.linies.length) return;
    const ul = $("resum-final");
    ul.innerHTML = "";
    let superen = 0;
    cistella.linies.forEach(l => {
      const li = document.createElement("li");
      li.innerHTML = "<span></span><b></b>";
      li.querySelector("span").textContent = `${l.quantitat} × ${l.nom} (${l.unitat})`;
      const p = perId.get(l.producte);
      if (excesDe(p, l.quantitat) > 0) {
        superen++;
        li.classList.add("supera");
        const s = document.createElement("small");
        s.className = "supera-max";
        s.textContent = ` ⚠ supera el màxim (${p.maxim})`;
        li.querySelector("span").appendChild(s);
      }
      li.querySelector("b").textContent = fp(l.punts);
      ul.appendChild(li);
    });
    const avisMax = $("resum-maxims");
    if (avisMax) {
      avisMax.hidden = superen === 0;
      avisMax.textContent = superen === 1 ? "⚠ Hi ha 1 producte per sobre del màxim per habitatge."
        : `⚠ Hi ha ${superen} productes per sobre del màxim per habitatge.`;
    }
    $("resum-unitats").textContent = `${cistella.unitats} unitats`;
    $("resum-punts").textContent = `${fp(cistella.punts_cistella)} punts`;
    $("resum-restants").textContent = `Li quedaran ${fp(cistella.punts_restants)} punts aquest període.`;
    dialeg.showModal();
  }
  $("boto-finalitzar").addEventListener("click", obreFinalitzar);
  $("barra-finalitzar").addEventListener("click", obreFinalitzar);
  $("tancar-final").addEventListener("click", () => dialeg.close());
  $("anar-cistella").addEventListener("click", () =>
    $("cistella-panell").scrollIntoView({ behavior: "smooth", block: "start" }));

  pinta();
})();
