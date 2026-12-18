const rail = document.querySelector("#rail");
if (rail) {
  const menu = document.querySelector("#menu");
  function toggleNav(open) {
    document.body.classList.toggle("nav-open", open);
    menu.setAttribute("aria-expanded", String(open));
  }
  menu.onclick = () => toggleNav(!document.body.classList.contains("nav-open"));
  document.querySelector(".scrim").onclick = () => toggleNav(false);
  rail.querySelector('[aria-current]')?.scrollIntoView({block: "nearest"});
  const finder = document.querySelector("#finder");
  const input = finder.querySelector("input");
  const results = finder.querySelector("section");
  const links = [...rail.querySelectorAll("nav a")];
  let timer, controller;
  function add(label, url, caption) {
    const link = document.createElement("a");
    link.href = url;
    link.textContent = label;
    const hint = document.createElement("small");
    hint.textContent = caption;
    link.append(hint);
    results.append(link);
  }
  function search() {
    clearTimeout(timer);
    controller?.abort();
    const query = input.value.trim();
    results.replaceChildren();
    links.filter(a => a.textContent.toLowerCase().includes(query.toLowerCase()))
      .forEach(a => add(a.textContent, a.href, "Page"));
    if (query.length < 2) return;
    controller = new AbortController();
    const signal = controller.signal;
    timer = setTimeout(async () => {
      try {
        const response = await fetch(finder.dataset.url + "?q=" + encodeURIComponent(query), {signal});
        const data = await response.json();
        if (signal.aborted) return;
        data.results.forEach(r => add(r.label, r.url, r.section));
        if (!results.childElementCount) results.textContent = "No matching pages or records.";
      } catch (error) {
        if (!signal.aborted) results.append("Could not load records. Try again.");
      }
    }, 250);
  }
  function openSearch() {
    finder.showModal();
    input.value = "";
    input.focus();
    search();
  }
  input.oninput = search;
  finder.querySelector("form").onsubmit = e => {
    if (e.submitter?.tagName !== "BUTTON") {
      e.preventDefault();
      results.querySelector("a")?.click();
    }
  };
  input.onkeydown = e => {
    if (e.key === "Enter") {
      e.preventDefault();
      results.querySelector("a")?.click();
    }
  };
  document.querySelector("#find").onclick = openSearch;
  finder.onclick = e => { if (e.target === finder) finder.close(); };
  document.addEventListener("click", e => {
    document.querySelectorAll(".account[open], .create[open]").forEach(d => {
      if (!d.contains(e.target)) d.open = false;
    });
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape") {
      toggleNav(false);
      document.querySelectorAll(".account, .create").forEach(d => d.open = false);
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      openSearch();
    }
  });
}
const filters = document.querySelector("#filters");
if (filters) {
  const toggle = document.querySelector("#filter-toggle");
  toggle.onclick = () => {
    filters.hidden = !filters.hidden;
    toggle.setAttribute("aria-expanded", String(!filters.hidden));
  };
  filters.onchange = e => location.search = e.target.value;
}
document.querySelectorAll("#result_list tbody tr, .recent tbody tr").forEach(row => {
  const link = row.querySelector("th a, td a");
  if (!link || document.body.classList.contains("popup")) return;
  row.classList.add("linked");
  row.onclick = e => {
    if (!e.target.closest("a, button, input, video, select, label, textarea, .action-checkbox") && !window.getSelection().toString()) link.click();
  };
});
document.querySelectorAll("td.field-status,td.field-moderation_state,td.field-priority").forEach(cell => {
  if (cell.children.length) return;
  const tag = document.createElement("span");
  tag.className = "tag";
  tag.textContent = cell.textContent;
  cell.replaceChildren(tag);
});
document.querySelectorAll(".tag").forEach(tag => {
  const value = tag.textContent.trim().toLowerCase();
  if (/^(approved|live|paid|active|completed|confirmed|delivered|accepted)/.test(value)) tag.classList.add("green");
  if (/^(new|submitted|sent|under review|assigned)/.test(value)) tag.classList.add("blue");
  if (/^(high|rejected|overdue|cancelled|suspended|lost)/.test(value)) tag.classList.add("red");
});
