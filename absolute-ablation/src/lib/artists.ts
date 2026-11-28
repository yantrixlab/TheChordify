// The Artists grid at the bottom of the home page. It starts with the artists people near the visitor listen to (14 shown), and from there the
// whole world's can be looked through: by language, region or country, or by name. Artists arrive a batch at a time, so the page never holds
// more pictures than the visitor has asked to see.
//
// The cards are buttons that open the song search, not links: the search page is kept out of Google's index, so a crawler should not be
// offered hundreds of addresses of it to read.

import { getArtistFilters, getArtistsPage, getHomeArtists, getApiErrorMessage } from "./api";
import type { ArtistFilters, ArtistHit } from "./api";
import { countryName } from "./country";

const FIRST = 14; // two rows on a wide screen
const BATCH = 28;
const NEAR = "near"; // the list the grid opens with

const el = <K extends keyof HTMLElementTagNameMap>(tag: K, className?: string, text?: string): HTMLElementTagNameMap[K] => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};

const searchFor = (name: string) => {
  window.location.href = "/search/?q=" + encodeURIComponent(name);
};

/** "AR" for "A. R. Rahman": shown behind the picture, and left there when there is none or it does not load. */
const initials = (name: string) =>
  name
    .split(/[^\p{L}\p{M}\p{N}]+/u)
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => Array.from(word)[0])
    .join("")
    .toUpperCase();

function card(a: ArtistHit): HTMLLIElement {
  const item = el("li");
  const button = el("button", "ar-item");
  button.type = "button";
  button.setAttribute("aria-label", "Songs by " + a.name);
  button.addEventListener("click", () => searchFor(a.name));
  const pic = el("span", "ar-pic");
  const letters = el("span", "ar-initials", initials(a.name));
  letters.setAttribute("aria-hidden", "true");
  pic.append(letters);
  if (a.image) {
    const img = el("img");
    img.alt = "";
    img.loading = "lazy";
    img.decoding = "async";
    img.referrerPolicy = "no-referrer";
    img.draggable = false;
    img.addEventListener("load", () => img.classList.add("on"), { once: true });
    img.addEventListener("error", () => img.remove(), { once: true });
    img.src = a.image;
    pic.append(img);
  }
  button.append(pic, el("span", "ar-name", a.name));
  item.append(button);
  return item;
}

export async function showArtists(country: string): Promise<void> {
  const box = document.getElementById("tr-artists") as HTMLElement;
  const grid = document.getElementById("ar-grid") as HTMLUListElement;
  const more = document.getElementById("ar-more") as HTMLButtonElement;
  const less = document.getElementById("ar-less") as HTMLButtonElement;
  const tools = document.getElementById("ar-tools") as HTMLElement;
  const scope = document.getElementById("ar-scope") as HTMLSelectElement;
  const query = document.getElementById("ar-q") as HTMLInputElement;
  const status = document.getElementById("ar-status") as HTMLElement;
  const none = document.getElementById("ar-none") as HTMLElement;
  const noneText = document.getElementById("ar-none-text") as HTMLElement;
  const songs = document.getElementById("ar-songs") as HTMLButtonElement;

  let near: ArtistHit[] = [];
  try {
    near = await getHomeArtists(country);
  } catch {
    near = [];
  }
  if (near.length < 7) return; // too few to make a grid worth showing

  // what is on screen; a "view" is one choice of scope and name
  let seen = new Set<string>(); // by id and by name, so an artist never shows twice
  let offset = 0; // how far into the server's list this view has read
  let left = false; // whether the server has more
  let expanded = false;
  let nearRest = false; // whether the rest of the opening list is still to be shown
  let view = 0; // answers to an earlier choice are dropped
  let busy = false;

  const append = (list: ArtistHit[], animate = true) => {
    let added = 0;
    for (const a of list) {
      const keys = [a.id, a.name.toLowerCase()].filter(Boolean);
      if (keys.some((k) => seen.has(k))) continue;
      keys.forEach((k) => seen.add(k));
      const item = card(a);
      if (animate) item.className = "new";
      grid.append(item);
      added++;
    }
    return added;
  };

  const chosen = () => {
    const name = query.value.trim();
    // a name typed while the opening list is shown is looked for everywhere
    return { name, from: scope.value === NEAR && name ? "all" : scope.value };
  };

  const buttons = () => {
    more.hidden = !(chosen().from === NEAR || left);
    less.hidden = !expanded;
    more.disabled = busy;
    more.textContent = busy ? "Loading…" : "Show more artists";
  };

  /** The next batch from the server for the chosen scope and name. */
  async function fetchBatch() {
    const mine = view;
    const { name, from } = chosen();
    busy = true;
    buttons();
    if (offset === 0 || from === NEAR) status.textContent = ""; // an earlier "could not load"
    try {
      let added = 0;
      do {
        const page = await getArtistsPage(from === NEAR ? "all" : from, name, offset, BATCH);
        if (mine !== view) return;
        added += append(page.artists);
        left = page.next !== null;
        offset = page.next ?? offset + page.artists.length;
        if (from !== NEAR) {
          status.textContent = page.total ? `${page.total.toLocaleString("en")} ${page.total === 1 ? "artist" : "artists"}` : "";
          if (!page.complete) status.textContent += " The full list is still loading; try again in a minute.";
          none.hidden = page.total > 0;
          noneText.textContent = name ? `No artist here is called “${name}”.` : "No artists here yet.";
          songs.hidden = !name;
          songs.textContent = `Search songs for “${name}”`;
        }
      } while (added === 0 && left); // a whole batch of artists already shown: take the next
    } catch (err) {
      if (mine !== view) return;
      status.textContent = getApiErrorMessage(err, "Could not load artists. Please try again.");
      left = true; // the button tries again
    }
    busy = false;
    buttons();
  }

  /** Starts the grid again for what is chosen now. */
  function show() {
    view++;
    seen = new Set();
    offset = 0;
    left = false;
    expanded = false;
    busy = false;
    nearRest = near.length > FIRST;
    grid.replaceChildren();
    none.hidden = true;
    status.textContent = "";
    if (chosen().from === NEAR) {
      append(near.slice(0, FIRST), false);
      buttons();
    } else {
      void fetchBatch();
    }
  }

  more.onclick = () => {
    if (busy) return;
    expanded = true;
    if (chosen().from === NEAR && nearRest) {
      nearRest = false;
      append(near.slice(FIRST)); // the rest of the opening list first, then the world's
      buttons();
    } else {
      void fetchBatch();
    }
  };
  less.onclick = () => {
    show();
    box.scrollIntoView({ block: "start" });
  };
  songs.onclick = () => searchFor(query.value.trim());

  let typing = 0;
  query.oninput = () => {
    window.clearTimeout(typing);
    typing = window.setTimeout(show, 250);
  };
  query.onkeydown = (e) => {
    if (e.key !== "Enter") return;
    window.clearTimeout(typing);
    show();
  };
  scope.onchange = () => show();

  query.value = "";
  scope.value = NEAR;
  show();
  box.hidden = false;

  try {
    fillScopes(scope, await getArtistFilters());
    tools.hidden = false;
  } catch {
    // without the filters the grid still works as the opening list and "Show more artists"
  }
}

function fillScopes(select: HTMLSelectElement, filters: ArtistFilters) {
  const option = (value: string, label: string) => {
    const o = el("option", "", label);
    o.value = value;
    return o;
  };
  const group = (label: string, options: HTMLOptionElement[]) => {
    const g = el("optgroup");
    g.label = label;
    g.append(...options);
    return g;
  };
  const countries = filters.countries.map((c) => ({ id: c.id, name: countryName(c.code) })).sort((a, b) => a.name.localeCompare(b.name));
  const groups = [
    group("By language", filters.languages.map((l) => option(l.id, l.name))),
    group("By region", filters.regions.map((r) => option(r.id, r.name))),
    group("By country", countries.map((c) => option(c.id, c.name))),
  ].filter((g) => g.children.length > 0);
  select.replaceChildren(option(NEAR, "Popular near you"), option("all", "All artists"), ...groups);
}
