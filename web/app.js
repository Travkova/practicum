const $ = (id) => document.getElementById(id);
const icon = (name) =>
  `<svg class="icon" aria-hidden="true"><use href="/static/icons.svg#${name}"/></svg>`;
document
  .querySelectorAll("[data-icon]")
  .forEach((el) => (el.outerHTML = icon(el.dataset.icon)));
const symbols = {
  payments: "credit-card",
  delivery: "truck",
  tech_support: "monitor",
  product_quality: "package",
  other: "message-square",
};
const escapeHTML = (value) =>
  String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const time = (s) =>
  new Date(s).toLocaleTimeString("ru", { hour: "2-digit", minute: "2-digit" });
const date = (s) =>
  new Date(s).toLocaleDateString("ru", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
const keys = ["category", "department", "priority"];
const labels = {
  category: "Категория",
  department: "Подразделение",
  priority: "Приоритет",
};
let options,
  rows,
  current,
  archived = false,
  timer,
  generation = 0;
let author = localStorage.getItem("author") || "Диспетчер";

function notify(message) {
  clearTimeout(timer);
  $("notice").textContent = message;
  $("notice").hidden = false;
  timer = setTimeout(() => ($("notice").hidden = true), 5000);
}

async function api(path, method = "GET", data) {
  const response = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!response.ok)
    throw Error(
      (await response.json().catch(() => ({}))).detail || "Сервис недоступен",
    );
  return response.json();
}

function choices(key, value) {
  return Object.entries(options[key])
    .map(
      ([k, v]) =>
        `<option value="${k}" ${k === value ? "selected" : ""}>${v}</option>`,
    )
    .join("");
}

function badge(key) {
  return `<span class="badge ${key}">${options.priority[key] || "Без анализа"}</span>`;
}

function showList(selected) {
  const query = $("search").value.trim().toLowerCase();
  const priority = $("filter").value;
  const group = rows.filter((r) => Boolean(r.decision) === archived);
  if (archived)
    group.sort((a, b) =>
      b.decision.saved_at.localeCompare(a.decision.saved_at),
    );
  $("count").textContent = group.length;
  $("filter").parentElement.classList.toggle("filtered", !!priority);
  const visible = group.filter((r) => {
    const hit =
      priority === "alert"
        ? r.prediction?.critical_alert
        : !priority ||
          (r.decision?.priority || r.prediction?.predicted_priority) ===
            priority;
    return (
      hit &&
      ("#" + r.id + " " + r.subject + " " + r.excerpt)
        .toLowerCase()
        .includes(query)
    );
  });
  const id = visible.find((r) => r.id === selected)?.id ?? visible[0]?.id;
  $("list").innerHTML =
    visible
      .map((r) => {
        const dept =
          r.decision?.department ||
          r.prediction?.predicted_department ||
          "other";
        const level = r.decision?.priority || r.prediction?.predicted_priority;
        return `<button class="ticket ${r.id === id ? "selected" : ""}" data-id="${r.id}">
      <span class="topic ${dept}">${icon(symbols[dept])}</span>
      <span class="summary"><span class="row meta">#${r.id} <span>${time(r.decision?.saved_at || r.created_at)}</span></span>
      <strong>${escapeHTML(r.subject || r.excerpt)}</strong>${badge(level)}
      ${!archived && r.prediction?.critical_alert && level !== "critical" ? "<small>Проверить риск</small>" : ""}</span></button>`;
      })
      .join("") || '<p class="empty">Заявок нет</p>';
  return openTicket(id);
}

async function openTicket(id) {
  const turn = ++generation;
  current = null;
  $("card").innerHTML =
    '<div class="empty">' +
    (id ? "Загрузка…" : "Нет заявок для просмотра") +
    "</div>";
  if (!id) return;
  const ticket = await api("/tickets/" + id);
  if (turn !== generation) return;
  current = ticket;
  document
    .querySelectorAll(".ticket")
    .forEach((el) =>
      el.classList.toggle("selected", Number(el.dataset.id) === id),
    );
  renderCard(ticket);
}

function metric(p, key) {
  const value = p["predicted_" + key],
    percent = Math.round(p["confidence_" + key] * 100);
  return `<div class="metric"><span>${labels[key]}</span>
    <b>${key === "priority" ? badge(value) : options.department[value]}</b>
    <div class="row">Уверенность модели <strong>${percent}%</strong></div>
    <div class="bar"><div style="width:${percent}%"></div></div></div>`;
}

function renderCard(r) {
  const p = r.prediction,
    d = r.decision;
  $("card").innerHTML = `
    <button id="back">${icon("arrow-left")} К списку</button>
    <div class="info">${icon("mail")} Заявка #${r.id} <span>·</span> ${date(r.created_at)}, ${time(r.created_at)}</div>
    <h2>${escapeHTML(r.subject || "Без темы")}</h2>
    <p class="text">${escapeHTML(r.text)}</p>
    ${
      p
        ? `<section class="model">
      <h3>${icon("sparkles")} Рекомендация модели</h3>
      <div class="metrics">${metric(p, "department")}${metric(p, "priority")}</div>
      <div class="category">Категория <b>${options.category[p.predicted_category]}</b></div>
      </section>
      ${p.critical_alert ? '<p class="danger">Возможен критический инцидент. Проверьте приоритет.</p>' : ""}
      ${p.needs_review ? '<p class="warning">Низкая уверенность модели. Проверьте назначение.</p>' : ""}`
        : '<p class="warning">Нет прогноза. Запустите анализ или назначьте вручную.</p>'
    }
    ${
      d
        ? `<section class="saved"><h3>${icon("circle-check")} Решение диспетчера</h3>
      ${keys.map((k) => `<p>${labels[k]} <b>${options[k][d[k]]}</b></p>`).join("")}
      <div class="meta">${escapeHTML(d.author)} · ${date(d.saved_at)}, ${time(d.saved_at)}</div></section>`
        : `<div class="actions"><button class="outline" id="edit">${icon("pencil")}${p ? "Изменить" : "Назначить вручную"}</button>
      <button class="primary" id="confirm">${icon(p ? "check" : "sparkles")}${p ? "Подтвердить" : "Анализировать"}</button></div>`
    }
  `;
  $("back").onclick = () => $("card").classList.remove("opened");
  if (d) return;
  $("edit").onclick = () => edit(r);
  $("confirm").onclick = async (event) => {
    event.currentTarget.disabled = true;
    try {
      if (p) await save(r.id, suggested(p));
      else {
        await api("/tickets/" + r.id + "/predict", "POST");
        await refresh(r.id);
      }
    } catch (err) {
      notify(err.message);
      if (current === r) renderCard(r);
    }
  };
}

const suggested = (p) =>
  Object.fromEntries(keys.map((k) => [k, p?.["predicted_" + k]]));
async function save(id, data) {
  await api("/tickets/" + id + "/decision", "PUT", { ...data, author });
  await refresh(id, true);
  notify("Решение сохранено в истории");
}

function modal(title, content, submit, action) {
  $("modalTitle").textContent = title;
  $("fields").innerHTML = content;
  $("submit").textContent = submit;
  $("error").textContent = "";
  $("form").onsubmit = async (event) => {
    event.preventDefault();
    $("submit").disabled = true;
    try {
      await action(Object.fromEntries(new FormData($("form"))));
      $("modal").close();
    } catch (err) {
      $("error").textContent = err.message;
    } finally {
      $("submit").disabled = false;
    }
  };
  $("modal").showModal();
}

function edit(r) {
  const values = suggested(r.prediction);
  modal(
    "Решение диспетчера",
    keys
      .map(
        (k) => `<label>${labels[k]}<select required name="${k}">
    <option value="">Выберите значение</option>${choices(k, values[k])}</select></label>`,
      )
      .join(""),
    "Сохранить решение",
    (data) => save(r.id, data),
  );
}

async function refresh(id, history = archived) {
  rows = await api("/tickets");
  if (history !== archived) {
    $("search").value = $("filter").value = "";
    $("list").scrollTop = 0;
  }
  archived = history;
  $("title").textContent = archived ? "История решений" : "Очередь заявок";
  $("history").classList.toggle("active", archived);
  $("queue").classList.toggle("active", !archived);
  await showList(id);
}

$("new").onclick = () =>
  modal(
    "Новая заявка",
    `
  <label>Тема<input name="subject" maxlength="300" placeholder="Кратко о проблеме"></label>
  <label>Текст обращения<textarea required name="text" maxlength="10000" rows="7" placeholder="Вставьте текст заявки"></textarea></label>`,
    "Создать и проанализировать",
    async (data) => {
      const { ticket_id: id } = await api("/tickets", "POST", data);
      try {
        await api("/tickets/" + id + "/predict", "POST");
      } catch (err) {
        notify(err.message);
      }
      $("search").value = $("filter").value = "";
      $("list").scrollTop = 0;
      await refresh(id, false);
      $("card").classList.add("opened");
    },
  );
$("profile").onclick = () =>
  modal(
    "Профиль",
    `<label>Имя диспетчера<input required name="author" maxlength="80" value="${escapeHTML(author)}"></label>`,
    "Сохранить",
    (data) => {
      if (!data.author.trim()) throw Error("Укажите имя");
      author = data.author.trim();
      localStorage.setItem("author", author);
      profile();
    },
  );
function profile() {
  $("profile").textContent = author
    .split(/\s+/)
    .slice(0, 2)
    .map((s) => s[0])
    .join("")
    .toUpperCase();
  $("profile").title = author;
}
$("close").onclick = () => $("modal").close();
$("list").onclick = (e) => {
  const button = e.target.closest(".ticket");
  if (!button) return;
  $("card").classList.add("opened");
  openTicket(Number(button.dataset.id)).catch((err) => notify(err.message));
};
for (const tab of ["history", "queue"])
  $(tab).onclick = () => {
    $("card").classList.remove("opened");
    refresh(null, tab === "history").catch((err) => notify(err.message));
  };
async function init() {
  options = await api("/options");
  profile();
  $("status").textContent = options.online
    ? "Модель активна"
    : "Модель недоступна";
  $("status").classList.toggle("offline", !options.online);
  $("filter").innerHTML =
    '<option value="">Все приоритеты</option>' +
    choices("priority") +
    '<option value="alert">Риск инцидента</option>';
  await refresh();
  for (const field of ["search", "filter"])
    $(field).oninput = () =>
      showList(current?.id).catch((err) => notify(err.message));
}
init().catch((err) => notify(err.message));
