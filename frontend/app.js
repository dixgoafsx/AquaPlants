import { api, auth } from "./services/api.js";
import { statusCard } from "./components/status-card.js";
import { alertBadge } from "./components/alert-badge.js";
import { renderTimeSeries } from "./components/time-series-chart.js";

const $ = (selector) => document.querySelector(selector);
const monitoredVariables = ["caudal", "consumo_hidrico", "nutrientes", "fotoperiodo", "ph", "temperatura", "humedad"];
const variableLabels = {
  caudal: "Caudal",
  consumo_hidrico: "Consumo hídrico",
  nutrientes: "Nutrientes",
  fotoperiodo: "Fotoperiodo",
  ph: "pH",
  temperatura: "Temperatura",
  humedad: "Humedad",
};
const roles = ["Administrador", "Supervisor", "Cliente"];
const pageSize = 50;
const phaseLabels = {
  germination: "En germinación",
  growing: "En crecimiento",
  ready_for_harvest: "Listo para cosecha",
  packed: "Empacado",
  in_transit: "En tránsito",
  delivered: "Entregado",
};
const healthLabels = { good: "Buena", warning: "En observación", critical: "Crítica" };
const orderStatusLabels = {
  pending: "Pendiente",
  processing: "En preparación",
  shipped: "En camino",
  delivered: "Entregado",
  cancelled: "Cancelado",
};
const allocationStatusLabels = {
  reserved: "Reservado",
  preparing: "En preparación",
  shipped: "En tránsito",
  delivered: "Entregado",
  cancelled: "Cancelado",
};
const viewTitles = {
  dashboard: "Resumen",
  status: "Estado actual",
  "crop-management": "Cultivos y lotes",
  history: "Historial",
  alerts: "Alertas",
  orders: "Mis productos / pedidos",
  admin: "Administración",
};
let chart;
let historyPoints = [];
let currentHistoryPage = 0;
let activeRole = null;
let activeView = null;
let cachedOrders = [];
let cachedCrops = [];
let cachedUsers = [];
let cachedAllocations = [];
let dashboardCrops = [];

function notify(message, target = "#toast") {
  const element = $(target);
  if (!element) return;
  element.textContent = message;
  if (target === "#toast") {
    element.style.display = "block";
    setTimeout(() => { element.style.display = "none"; }, 4000);
  }
}

function roleCanSee(element, role) {
  return !element.dataset.roles || element.dataset.roles.split(",").includes(role);
}

function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString();
}

function formatTimestamp(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function addCell(row, value) {
  const cell = document.createElement("td");
  cell.textContent = value === null || value === undefined || value === "" ? "—" : String(value);
  row.append(cell);
  return cell;
}

function createButton(text, className, datasetName, datasetValue) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = className;
  button.dataset[datasetName] = datasetValue;
  button.textContent = text;
  return button;
}

async function showApp(role = null) {
  if (!role) {
    try {
      role = (await api("/auth/me")).role;
    } catch (error) {
      auth.clear();
      showLogin();
      notify(error.message);
      return;
    }
  }
  if (!roles.includes(role)) {
    auth.clear();
    showLogin();
    notify("El usuario no tiene un rol habilitado.");
    return;
  }
  activeRole = role;
  document.body.classList.add("authenticated");
  $("#login-panel").classList.add("d-none");
  $("#app-panel").classList.remove("d-none");
  $("#main-nav").classList.remove("d-none");
  $("#logout").classList.remove("d-none");
  $("#welcome").textContent = `Sesión iniciada como ${role}`;
  document.querySelectorAll("[data-roles]").forEach((element) => {
    element.classList.toggle("d-none", !roleCanSee(element, role));
  });
  document.querySelectorAll("[data-nav-title-client]").forEach((link) => {
    link.textContent = `📦 ${role === "Cliente" ? link.dataset.navTitleClient : link.dataset.navTitleAdmin}`;
  });
  const requestedView = window.location.hash.slice(1);
  await navigateTo(requestedView || (role === "Cliente" ? "orders" : "dashboard"), false);
}

function showLogin() {
  activeRole = null;
  activeView = null;
  document.body.classList.remove("authenticated");
  $("#main-nav").classList.add("d-none");
  $("#app-panel").classList.add("d-none");
  $("#login-panel").classList.remove("d-none");
  $("#logout").classList.add("d-none");
  $("#password").value = "";
  document.querySelectorAll(".view-panel").forEach((view) => view.classList.remove("active-view"));
}

async function navigateTo(viewId, updateHash = true) {
  const view = document.querySelector(`[data-view="${viewId}"]`);
  const fallback = activeRole === "Cliente" ? "orders" : "dashboard";
  const target = view && roleCanSee(view, activeRole) ? view : document.querySelector(`[data-view="${fallback}"]`);
  if (!target) return;
  activeView = target.dataset.view;
  document.querySelectorAll(".view-panel").forEach((item) => {
    item.classList.toggle("active-view", item === target);
  });
  document.querySelectorAll("[data-view-target]").forEach((link) => {
    link.classList.toggle("active", link.dataset.viewTarget === activeView);
  });
  $("#dashboard-title").textContent = activeView === "orders" && activeRole === "Administrador"
    ? "Pedidos y entregas"
    : viewTitles[activeView];
  if (updateHash && window.location.hash !== `#${activeView}`) {
    window.history.pushState(null, "", `#${activeView}`);
  }
  await loadView(activeView);
}

async function loadView(view) {
  if (view === "dashboard" || view === "status") {
    await refreshDashboard();
  } else if (view === "crop-management") {
    await refreshCrops();
  } else if (view === "history") {
    await refreshCrops();
  } else if (view === "alerts") {
    await refreshAlerts();
  } else if (view === "orders") {
    await Promise.all([refreshOrders(), refreshAllocations()]);
  } else if (view === "admin") {
    await Promise.all([refreshUsers(), refreshInstallations(), refreshAllocations()]);
  }
}

function renderHistoryPage() {
  const tbody = $("#history-rows");
  tbody.replaceChildren();
  const start = currentHistoryPage * pageSize;
  historyPoints.slice(start, start + pageSize).forEach((point) => {
    const row = document.createElement("tr");
    [
      formatTimestamp(point.timestamp),
      point.tipo_variable,
      point.valor,
      point.unidad,
      point.id_cultivo,
    ].forEach((value) => addCell(row, value));
    tbody.append(row);
  });
  const pages = Math.max(1, Math.ceil(historyPoints.length / pageSize));
  $("#history-page-label").textContent = `Página ${currentHistoryPage + 1} de ${pages}`;
  $("#history-prev").disabled = currentHistoryPage === 0;
  $("#history-next").disabled = currentHistoryPage >= pages - 1;
}

async function refreshDashboard() {
  renderDashboardState($("#summary"), "Cargando resumen...");
  renderDashboardState($("#dashboard-crops"), "Cargando cultivos...");
  renderDashboardState($("#averages"), "Cargando promedios...");
  if (activeView === "dashboard") {
    renderDashboardState($("#compare-rows"), "Cargando comparación...");
    $("#compare-message").textContent = "";
  }
  try {
    const data = await api("/dashboard");
    if (!Number.isFinite(data.active_alerts) || !Number.isFinite(data.offline_devices)
        || !Array.isArray(data.crops) || !Array.isArray(data.averages_24h)) {
      throw new Error("La respuesta del dashboard no tiene el formato esperado.");
    }
    dashboardCrops = data.crops;
    const offlineNames = Array.isArray(data.offline_device_names) ? data.offline_device_names : [];
    const offlineSummary = data.offline_devices && offlineNames.length
      ? `Sin conexión: ${offlineNames.slice(0, 3).join(", ")}${offlineNames.length > 3 ? ` y ${offlineNames.length - 3} más` : ""}`
      : data.offline_devices ? "Revisar conectividad" : "Sin equipos offline";
    $("#summary").replaceChildren(
      statusCard("Alertas sin confirmar", data.active_alerts, data.active_alerts ? "Requieren revisión" : "Sin alertas pendientes", data.active_alerts ? "⚠" : "✔", data.active_alerts ? "alert" : "normal"),
      statusCard("Dispositivos offline", data.offline_devices, offlineSummary, data.offline_devices ? "🔴" : "🟢", data.offline_devices ? "warning" : "normal"),
      statusCard("Cultivos activos", data.crops.length, "Incluye cultivos visibles para tu rol", "🌱", data.crops.length ? "normal" : "neutral"),
    );
    const cropCards = data.crops.map((crop) => {
      const noStock = Number(crop.available_quantity) <= 0;
      const state = crop.health_status === "critical"
        ? "alert"
        : crop.health_status === "warning" || !crop.device_online || noStock
          ? "warning"
          : "normal";
      const stock = `${crop.available_quantity} ${crop.quantity_unit}`;
      const deviceState = crop.device_online ? "Dispositivo en línea" : "Dispositivo sin conexión";
      const cropHealth = healthLabels[crop.health_status] || crop.health_status;
      return statusCard(
        `${crop.name} · ${phaseLabels[crop.production_phase] || crop.production_phase}`,
        stock,
        `${cropHealth} · ${noStock ? "Sin existencias" : "Existencia disponible"} · ${deviceState} · Fecha ${formatDate(crop.estimated_availability)}`,
        state === "alert" ? "⚠" : state === "warning" ? "◉" : "🌱",
        state,
      );
    });
    if (cropCards.length) {
      $("#dashboard-crops").replaceChildren(...cropCards);
    } else {
      renderDashboardState($("#dashboard-crops"), "No hay cultivos activos visibles para esta cuenta.");
    }
    const averages = data.averages_24h.filter((average) => monitoredVariables.includes(average.variable));
    const averageCards = averages.map((average) =>
      statusCard(
        `Promedio ${variableLabels[average.variable] || average.variable}`,
        `${average.average} ${average.unit}`,
        "Últimas 24 horas",
        "∑",
        "neutral",
      ));
    if (averageCards.length) {
      $("#averages").replaceChildren(...averageCards);
    } else {
      renderDashboardState($("#averages"), "Sin mediciones en las últimas 24 horas.");
    }
    const cards = $("#crop-cards");
    cards.replaceChildren();
    data.crops.forEach((crop) => {
      const byVariable = new Map(crop.latest_measurements.map((reading) => [reading.tipo_variable, reading]));
      cards.append(statusCard(
        `${crop.name} · ${phaseLabels[crop.production_phase] || crop.production_phase}`,
        `${crop.available_quantity} ${crop.quantity_unit}`,
        `${healthLabels[crop.health_status] || crop.health_status} · ${crop.device_status} · Disponible ${formatDate(crop.estimated_availability)}`,
        crop.health_status === "critical" ? "⚠" : "🌱",
        crop.health_status === "critical" ? "alert" : crop.health_status === "warning" || !crop.device_online ? "warning" : "normal",
      ));
      monitoredVariables.forEach((variable) => {
        const reading = byVariable.get(variable);
        const icon = !reading ? "⏸" : reading.status === "alert" ? "⚠" : "✔";
        const state = !reading ? "Sin datos" : reading.status === "alert" ? "En alerta" : "Normal";
        const timestamp = reading ? ` · ${formatTimestamp(reading.timestamp)}` : "";
        cards.append(statusCard(
          `${crop.name} · ${variableLabels[variable] || variable}`,
          reading ? `${reading.valor} ${reading.unidad}` : "—",
          `${state}${timestamp} · ${crop.device_status}`,
          icon,
          !reading ? "neutral" : reading.status === "alert" ? "alert" : "normal",
        ));
      });
    });
    if (!data.crops.length) renderDashboardState(cards, "No hay cultivos activos visibles para esta cuenta.");
    $("#dashboard-updated").textContent = `Actualizado ${formatTimestamp(new Date().toISOString())}`;
    const cropSelect = $("#crop-filter");
    if (cropSelect) {
      const selected = cropSelect.value;
      cropSelect.replaceChildren(new Option("Todos", ""));
      data.crops.forEach((crop) => cropSelect.add(new Option(crop.name, crop.id)));
      cropSelect.value = selected;
    }
    if (activeView === "dashboard") await refreshComparison();
  } catch (error) {
    dashboardCrops = [];
    renderDashboardState($("#summary"), `No se pudo cargar el resumen: ${error.message}`, { error: true, retry: refreshDashboard });
    renderDashboardState($("#dashboard-crops"), "No se pudo cargar la disponibilidad de cultivos.", { error: true, retry: refreshDashboard });
    renderDashboardState($("#averages"), "No se pudieron cargar los promedios.", { error: true, retry: refreshDashboard });
    renderDashboardState($("#crop-cards"), "No se pudo cargar el estado de cultivos.", { error: true, retry: refreshDashboard });
    if (activeView === "dashboard") {
      renderDashboardState($("#compare-rows"), "No se pudo cargar la comparación porque falló el resumen.", { error: true, retry: refreshDashboard });
    }
    if (!auth.getToken()) showLogin();
    else notify(error.message);
  }
}

function renderDashboardState(container, message, options = {}) {
  container.replaceChildren();
  const state = document.createElement("div");
  state.className = `dashboard-state${options.error ? " dashboard-state--error" : ""}`;
  state.setAttribute("role", options.error ? "alert" : "status");
  const text = document.createElement("p");
  text.textContent = message;
  state.append(text);
  if (options.retry) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn-sm btn-outline-success";
    button.textContent = "Reintentar";
    button.addEventListener("click", options.retry);
    state.append(button);
  }
  if (container.tagName === "TBODY") {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 5;
    cell.append(state);
    row.append(cell);
    container.append(row);
  } else {
    container.append(state);
  }
}

async function refreshComparison() {
  const tbody = $("#compare-rows");
  const variable = $("#compare-variable").value;
  renderDashboardState(tbody, "Cargando comparación...");
  $("#compare-message").textContent = "";
  try {
    const rows = await api(`/dashboard/compare?variable=${encodeURIComponent(variable)}`);
    if (!Array.isArray(rows)) throw new Error("La respuesta del comparador no tiene el formato esperado.");
    if (!rows.length) {
      renderDashboardState(tbody, "No hay cultivos activos visibles para comparar.");
      return;
    }
    const readingsByCrop = new Map();
    dashboardCrops.forEach((crop) => {
      const reading = crop.latest_measurements.find((item) => item.tipo_variable === variable);
      if (reading) readingsByCrop.set(crop.id, reading);
    });
    rows.forEach((item) => {
      const reading = item.measurement;
      const evaluatedReading = readingsByCrop.get(item.crop_id);
      const state = !reading || !evaluatedReading
        ? "neutral"
        : evaluatedReading.status === "alert" ? "alert" : "normal";
      const row = document.createElement("tr");
      if (state === "alert") row.classList.add("table-danger");
      [
        item.crop_name,
        reading ? reading.valor : "Sin mediciones",
        reading ? reading.unidad : "—",
        reading ? formatTimestamp(reading.timestamp) : "—",
      ].forEach((value) => addCell(row, value));
      const status = document.createElement("td");
      const badge = document.createElement("span");
      badge.className = `dashboard-badge dashboard-badge--${state}`;
      badge.textContent = !reading
        ? "Sin datos"
        : !evaluatedReading ? "Estado no disponible"
          : state === "alert" ? "Fuera de umbral" : "Sin alerta reportada";
      status.append(badge);
      row.append(status);
      tbody.append(row);
    });
  } catch (error) {
    renderDashboardState(tbody, `No se pudo cargar el comparador: ${error.message}`, { error: true, retry: refreshComparison });
    $("#compare-message").textContent = "Comprueba la conexión e inténtalo nuevamente.";
    notify(error.message);
  }
}

async function refreshAlerts() {
  try {
    const alerts = await api("/alerts");
    const tbody = $("#alert-rows");
    tbody.replaceChildren();
    alerts.forEach((alert) => {
      const row = document.createElement("tr");
      const severity = document.createElement("td");
      severity.innerHTML = alertBadge(alert.severity);
      row.append(severity);
      [
        alert.crop_id,
        alert.variable,
        alert.value,
        formatTimestamp(alert.created_at),
      ].forEach((value) => addCell(row, value));
      const actions = document.createElement("td");
      actions.append(createButton("Marcar atendida", "btn btn-sm btn-outline-success", "ack", alert.id));
      row.append(actions);
      tbody.append(row);
    });
  } catch (error) {
    notify(error.message);
  }
}

async function refreshCrops() {
  try {
    const crops = await api("/inventory/crops");
    cachedCrops = crops;
    const tbody = $("#crop-rows");
    tbody.replaceChildren();
    crops.forEach((crop) => {
      const row = document.createElement("tr");
      addCell(row, crop.id);
      addCell(row, crop.installation_id);
      addCell(row, `${crop.name}${crop.species ? ` · ${crop.species}` : ""}`);
      addCell(row, phaseLabels[crop.production_phase] || crop.production_phase);
      addCell(row, `${crop.available_quantity} ${crop.quantity_unit}`);
      addCell(row, healthLabels[crop.health_status] || crop.health_status);
      addCell(row, formatDate(crop.estimated_availability));
      const actions = document.createElement("td");
      actions.append(
        createButton("Editar", "btn btn-sm btn-outline-success", "editCrop", crop.id),
        document.createTextNode(" "),
        createButton("Archivar", "btn btn-sm btn-outline-danger", "archiveCrop", crop.id),
      );
      row.append(actions);
      tbody.append(row);
    });
    const filter = $("#crop-filter");
    if (filter) {
      const selected = filter.value;
      filter.replaceChildren(new Option("Todos", ""));
      crops.forEach((crop) => filter.add(new Option(crop.name, crop.id)));
      filter.value = selected;
    }
    if (!$("#crop-installation-id").value && crops.length) {
      $("#crop-installation-id").value = crops[0].installation_id;
    }
  } catch (error) {
    notify(error.message, "#crop-message");
  }
}

async function refreshUsers() {
  try {
    const users = await api("/inventory/users");
    cachedUsers = users;
    const tbody = $("#user-rows");
    tbody.replaceChildren();
    users.forEach((user) => {
      const row = document.createElement("tr");
      addCell(row, user.id);
      addCell(row, user.name);
      addCell(row, user.email);
      addCell(row, user.role);
      addCell(row, user.active ? "Activo" : "Inactivo");
      const actions = document.createElement("td");
      actions.append(
        createButton("Editar", "btn btn-sm btn-outline-success", "editUser", user.id),
        document.createTextNode(" "),
        createButton(
          user.active ? "Desactivar" : "Reactivar",
          `btn btn-sm ${user.active ? "btn-outline-danger" : "btn-outline-primary"}`,
          "toggleUser",
          user.id,
        ),
      );
      row.append(actions);
      tbody.append(row);
    });
  } catch (error) {
    notify(error.message, "#user-message");
  }
}

async function refreshInstallations() {
  try {
    const installations = await api("/inventory/installations");
    const tbody = $("#installation-rows");
    tbody.replaceChildren();
    installations.forEach((installation) => {
      const row = document.createElement("tr");
      addCell(row, installation.id);
      addCell(row, installation.name);
      addCell(row, installation.location);
      const action = document.createElement("td");
      action.append(createButton("Usar ID", "btn btn-sm btn-outline-success", "useInstallation", installation.id));
      row.append(action);
      tbody.append(row);
    });
  } catch (error) {
    notify(error.message, "#device-message");
  }
}

async function refreshOrders() {
  try {
    const orders = await api("/orders");
    cachedOrders = orders;
    const tbody = $("#order-rows");
    tbody.replaceChildren();
    orders.forEach((order) => {
      const row = document.createElement("tr");
      addCell(row, order.id);
      if (activeRole === "Administrador") addCell(row, order.customer_email || order.customer_id);
      addCell(row, order.product_name);
      addCell(row, `${order.quantity} ${order.quantity_unit}`);
      addCell(row, order.delivery_address);
      const status = document.createElement("td");
      status.textContent = orderStatusLabels[order.status] || order.status;
      if (activeRole === "Administrador") {
        const select = document.createElement("select");
        select.dataset.orderStatus = order.id;
        Object.entries(orderStatusLabels).forEach(([value, label]) => select.add(new Option(label, value)));
        select.value = order.status;
        status.replaceChildren(select);
      }
      row.append(status);
      const actions = document.createElement("td");
      const canEdit = activeRole === "Administrador" || order.status === "pending";
      const canCancel = activeRole === "Administrador" || ["pending", "processing"].includes(order.status);
      if (canEdit) actions.append(createButton("Editar", "btn btn-sm btn-outline-success", "editOrder", order.id), document.createTextNode(" "));
      if (canCancel) actions.append(createButton("Cancelar", "btn btn-sm btn-outline-danger", "cancelOrder", order.id));
      if (activeRole === "Administrador") {
        actions.append(document.createTextNode(" "), createButton("Actualizar estado", "btn btn-sm btn-primary", "updateOrderStatus", order.id));
      }
      row.append(actions);
      tbody.append(row);
    });
  } catch (error) {
    notify(error.message, "#order-message");
  }
}

async function refreshAllocations() {
  try {
    const allocations = await api("/allocations");
    cachedAllocations = allocations;
    if (activeRole === "Cliente") {
      const tbody = $("#allocation-rows");
      tbody.replaceChildren();
      allocations.forEach((allocation) => {
        const row = document.createElement("tr");
        addCell(row, `${allocation.product_name}${allocation.species ? ` · ${allocation.species}` : ""}`);
        addCell(row, phaseLabels[allocation.production_phase] || allocation.production_phase);
        addCell(row, `${allocation.quantity} ${allocation.quantity_unit}`);
        addCell(row, healthLabels[allocation.health_status] || allocation.health_status);
        addCell(row, formatDate(allocation.estimated_availability));
        addCell(row, allocationStatusLabels[allocation.status] || allocation.status);
        addCell(row, formatDate(allocation.estimated_delivery));
        const action = document.createElement("td");
        action.append(createButton("Ver detalle", "btn btn-sm btn-outline-success", "detailAllocation", allocation.id));
        row.append(action);
        tbody.append(row);
      });
      return;
    }
    const tbody = $("#admin-allocation-rows");
    tbody.replaceChildren();
    allocations.forEach((allocation) => {
      const row = document.createElement("tr");
      addCell(row, `${allocation.customer_name} · ${allocation.customer_email}`);
      addCell(row, allocation.product_name);
      addCell(row, `${allocation.quantity} ${allocation.quantity_unit}`);
      addCell(row, phaseLabels[allocation.production_phase] || allocation.production_phase);
      const status = document.createElement("td");
      const select = document.createElement("select");
      select.dataset.allocationStatus = allocation.id;
      Object.entries(allocationStatusLabels).forEach(([value, label]) => select.add(new Option(label, value)));
      select.value = allocation.status;
      status.append(select);
      row.append(status);
      addCell(row, formatDate(allocation.estimated_delivery));
      const actions = document.createElement("td");
      if (["reserved", "preparing"].includes(allocation.status)) {
        actions.append(createButton("Editar", "btn btn-sm btn-outline-success", "editAllocation", allocation.id), document.createTextNode(" "));
        actions.append(createButton("Eliminar", "btn btn-sm btn-outline-danger", "deleteAllocation", allocation.id), document.createTextNode(" "));
      }
      actions.append(createButton("Guardar estado", "btn btn-sm btn-primary", "updateAllocationStatus", allocation.id));
      row.append(actions);
      tbody.append(row);
    });
  } catch (error) {
    notify(error.message, activeRole === "Cliente" ? "#order-message" : "#allocation-message");
  }
}

function resetOrderForm() {
  $("#order-form").reset();
  $("#order-id").value = "";
  $("#order-submit").textContent = "Crear solicitud";
  $("#order-cancel-edit").classList.add("d-none");
}

function resetUserEditForm() {
  $("#user-edit-form").reset();
  $("#edit-user-id").value = "";
  $("#user-cancel-edit").classList.add("d-none");
}

function resetCropUpdateForm() {
  $("#crop-update-form").reset();
  $("#crop-update-id").value = "";
  $("#crop-cancel-edit").classList.add("d-none");
  $("#crop-deactivate").classList.add("d-none");
}

function resetAllocationForm() {
  $("#allocation-form").reset();
  $("#allocation-id").value = "";
  $("#allocation-submit").textContent = "Asignar lote";
  $("#allocation-cancel-edit").classList.add("d-none");
}

function showAllocationDetails(details) {
  const content = $("#allocation-detail-content");
  content.replaceChildren();
  const values = [
    ["Producto/lote", `${details.product_name}${details.species ? ` · ${details.species}` : ""}`],
    ["Fase productiva", phaseLabels[details.production_phase] || details.production_phase],
    ["Cantidad comprometida", `${details.quantity} ${details.quantity_unit}`],
    ["Salud/calidad", healthLabels[details.health_status] || details.health_status],
    ["Estado", allocationStatusLabels[details.status] || details.status],
    ["Disponibilidad estimada", formatDate(details.estimated_availability)],
    ["Entrega estimada", formatDate(details.estimated_delivery)],
  ];
  values.forEach(([label, value]) => {
    const term = document.createElement("dt");
    term.textContent = label;
    const description = document.createElement("dd");
    description.textContent = value;
    content.append(term, description);
  });
  $("#allocation-detail").showModal();
}

$("#login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const submitButton = event.currentTarget.querySelector('button[type="submit"]');
  const message = $("#login-message");
  submitButton.disabled = true;
  submitButton.textContent = "Validando...";
  message.textContent = "";
  message.classList.remove("message--error");
  try {
    const result = await api("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email: $("#email").value, password: $("#password").value }),
    });
    auth.setToken(result.access_token);
    await showApp(result.role);
  } catch (error) {
    message.textContent = error.message;
    message.classList.add("message--error");
  } finally {
    submitButton.disabled = false;
    submitButton.textContent = "Iniciar sesión";
  }
});

$("#forgot-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const result = await api("/auth/forgot-password", {
      method: "POST",
      body: JSON.stringify({ email: $("#recovery-email").value }),
    });
    notify(result.message, "#login-message");
  } catch (error) {
    notify(error.message, "#login-message");
  }
});

$("#reset-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const result = await api("/auth/reset-password", {
      method: "POST",
      body: JSON.stringify({ token: $("#recovery-token").value, new_password: $("#new-password").value }),
    });
    notify(result.message, "#login-message");
  } catch (error) {
    notify(error.message, "#login-message");
  }
});

$("#logout").addEventListener("click", async () => {
  try {
    await api("/auth/logout", { method: "POST" });
  } catch (error) {
    notify(`Sesión cerrada en este navegador; no se pudo revocar el token remoto: ${error.message}`);
  } finally {
    auth.clear();
    showLogin();
  }
});

window.addEventListener("auth:expired", () => {
  showLogin();
  notify("La sesión expiró. Inicia sesión nuevamente.");
});

$("#main-nav").addEventListener("click", (event) => {
  const link = event.target.closest("[data-view-target]");
  if (!link) return;
  event.preventDefault();
  navigateTo(link.dataset.viewTarget);
});

window.addEventListener("popstate", () => {
  if (activeRole) navigateTo(window.location.hash.slice(1), false);
});

$("#compare-variable").addEventListener("change", () => {
  refreshComparison().catch((error) => notify(error.message));
});

$("#dashboard-refresh").addEventListener("click", () => {
  refreshDashboard();
});

$("#history-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const params = new URLSearchParams();
    if ($("#crop-filter").value) params.set("crop_id", $("#crop-filter").value);
    if ($("#variable-filter").value) params.set("variable", $("#variable-filter").value);
    if ($("#start-date").value) params.set("start", new Date($("#start-date").value).toISOString());
    if ($("#end-date").value) params.set("end", new Date($("#end-date").value).toISOString());
    const result = await api(`/history?${params}`);
    historyPoints = result.measurements;
    currentHistoryPage = 0;
    renderHistoryPage();
    $("#history-message").textContent = `${historyPoints.length} mediciones`;
    if (chart) chart.destroy();
    renderTimeSeries($("#history-chart"), historyPoints, result.normal_range);
    chart = window.Chart.getChart($("#history-chart"));
  } catch (error) {
    notify(error.message, "#history-message");
  }
});

$("#history-prev").addEventListener("click", () => {
  currentHistoryPage -= 1;
  renderHistoryPage();
});
$("#history-next").addEventListener("click", () => {
  currentHistoryPage += 1;
  renderHistoryPage();
});

$("#alert-rows").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-ack]");
  if (!button) return;
  try {
    await api(`/alerts/${button.dataset.ack}/acknowledge`, { method: "POST" });
    await refreshAlerts();
  } catch (error) {
    notify(error.message);
  }
});

$("#crop-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const crop = await api("/inventory/crops", {
      method: "POST",
      body: JSON.stringify({
        installation_id: $("#crop-installation-id").value,
        name: $("#crop-name").value,
        species: $("#crop-species").value || null,
        production_phase: $("#crop-phase").value,
        available_quantity: Number($("#crop-quantity").value),
        quantity_unit: $("#crop-unit").value,
        health_status: $("#crop-health").value,
        estimated_availability: $("#crop-availability").value || null,
      }),
    });
    notify(`Cultivo creado: ${crop.name}`, "#crop-message");
    event.target.reset();
    $("#crop-quantity").value = "0";
    await refreshCrops();
  } catch (error) {
    notify(error.message, "#crop-message");
  }
});

$("#crop-update-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const id = $("#crop-update-id").value;
    const crop = await api(`/inventory/crops/${id}`, {
      method: "PUT",
      body: JSON.stringify({
        name: $("#crop-update-name").value,
        species: $("#crop-update-species").value || null,
        production_phase: $("#crop-update-phase").value,
        available_quantity: Number($("#crop-update-quantity").value),
        quantity_unit: $("#crop-update-unit").value,
        health_status: $("#crop-update-health").value,
        estimated_availability: $("#crop-update-availability").value || null,
      }),
    });
    notify(`Cultivo actualizado: ${crop.name}`, "#crop-message");
    resetCropUpdateForm();
    await refreshCrops();
  } catch (error) {
    notify(error.message, "#crop-message");
  }
});

$("#crop-cancel-edit").addEventListener("click", resetCropUpdateForm);
$("#crop-deactivate").addEventListener("click", async () => {
  const id = $("#crop-update-id").value;
  if (!id) return;
  try {
    await api(`/inventory/crops/${id}`, { method: "DELETE" });
    notify("Cultivo archivado; se conserva el historial", "#crop-message");
    resetCropUpdateForm();
    await refreshCrops();
  } catch (error) {
    notify(error.message, "#crop-message");
  }
});

$("#crop-rows").addEventListener("click", (event) => {
  const edit = event.target.closest("[data-edit-crop]");
  if (edit) {
    const crop = cachedCrops.find((item) => item.id === edit.dataset.editCrop);
    if (!crop) return;
    $("#crop-update-id").value = crop.id;
    $("#crop-update-name").value = crop.name;
    $("#crop-update-species").value = crop.species || "";
    $("#crop-update-phase").value = crop.production_phase;
    $("#crop-update-quantity").value = crop.available_quantity;
    $("#crop-update-unit").value = crop.quantity_unit;
    $("#crop-update-health").value = crop.health_status;
    $("#crop-update-availability").value = crop.estimated_availability || "";
    $("#crop-cancel-edit").classList.remove("d-none");
    $("#crop-deactivate").classList.remove("d-none");
    $("#crop-update-name").focus();
    return;
  }
  const archive = event.target.closest("[data-archive-crop]");
  if (archive) {
    const crop = cachedCrops.find((item) => item.id === archive.dataset.archiveCrop);
    if (!crop) return;
    $("#crop-update-id").value = crop.id;
    $("#crop-deactivate").click();
  }
});

$("#user-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const created = await api("/inventory/users", {
      method: "POST",
      body: JSON.stringify({
        name: $("#new-user-name").value,
        email: $("#new-user-email").value,
        password: $("#new-user-password").value,
        role: $("#new-user-role").value,
      }),
    });
    notify(`Usuario creado: ${created.name} (${created.role})`, "#user-message");
    event.target.reset();
    await refreshUsers();
  } catch (error) {
    notify(error.message, "#user-message");
  }
});

$("#user-edit-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const user = await api(`/inventory/users/${$("#edit-user-id").value}`, {
      method: "PUT",
      body: JSON.stringify({
        name: $("#edit-user-name").value,
        email: $("#edit-user-email").value,
        password: $("#edit-user-password").value || null,
        role: $("#edit-user-role").value,
      }),
    });
    notify(`Usuario actualizado: ${user.name}`, "#user-message");
    resetUserEditForm();
    await refreshUsers();
  } catch (error) {
    notify(error.message, "#user-message");
  }
});

$("#user-cancel-edit").addEventListener("click", resetUserEditForm);
$("#user-rows").addEventListener("click", async (event) => {
  const edit = event.target.closest("[data-edit-user]");
  if (edit) {
    const user = cachedUsers.find((item) => item.id === edit.dataset.editUser);
    if (!user) return;
    $("#edit-user-id").value = user.id;
    $("#edit-user-name").value = user.name;
    $("#edit-user-email").value = user.email;
    $("#edit-user-role").value = user.role;
    $("#edit-user-password").value = "";
    $("#user-cancel-edit").classList.remove("d-none");
    $("#edit-user-name").focus();
    return;
  }
  const toggle = event.target.closest("[data-toggle-user]");
  if (!toggle) return;
  const user = cachedUsers.find((item) => item.id === toggle.dataset.toggleUser);
  if (!user) return;
  try {
    await api(`/inventory/users/${user.id}/active`, {
      method: "PATCH",
      body: JSON.stringify({ active: !user.active }),
    });
    notify(user.active ? "Usuario desactivado" : "Usuario reactivado", "#user-message");
    await refreshUsers();
  } catch (error) {
    notify(error.message, "#user-message");
  }
});

$("#installation-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const installation = await api("/inventory/installations", {
      method: "POST",
      body: JSON.stringify({
        name: $("#new-installation-name").value,
        location: $("#new-installation-location").value || null,
      }),
    });
    notify(`Instalación creada: ${installation.id}`, "#device-message");
    event.target.reset();
    await refreshInstallations();
  } catch (error) {
    notify(error.message, "#device-message");
  }
});

$("#installation-rows").addEventListener("click", (event) => {
  const button = event.target.closest("[data-use-installation]");
  if (!button) return;
  $("#crop-installation-id").value = button.dataset.useInstallation;
  $("#installation-id").value = button.dataset.useInstallation;
  $("#crop-name").focus();
});

$("#installation-deactivate-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await api(`/inventory/installations/${$("#installation-deactivate-id").value}`, { method: "DELETE" });
    notify("Instalación y nodos desactivados", "#device-message");
    event.target.reset();
    await refreshInstallations();
  } catch (error) {
    notify(error.message, "#device-message");
  }
});

$("#assignment-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await api("/inventory/user-crops", {
      method: "POST",
      body: JSON.stringify({ user_id: $("#assignment-user-id").value, crop_id: $("#assignment-crop-id").value }),
    });
    notify("Cultivo asignado al supervisor", "#device-message");
    event.target.reset();
  } catch (error) {
    notify(error.message, "#device-message");
  }
});

$("#device-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const device = await api("/inventory/devices", {
      method: "POST",
      body: JSON.stringify({ installation_id: $("#installation-id").value, name: $("#device-name").value }),
    });
    notify(`Dispositivo ${device.id} creado. Guarda esta API Key ahora: ${device.api_key}`, "#device-message");
    event.target.reset();
  } catch (error) {
    notify(error.message, "#device-message");
  }
});

const bindPostForm = (selector, path, getData, success, afterSuccess = null) => {
  $(selector).addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      const result = await api(path, { method: "POST", body: JSON.stringify(getData()) });
      notify(success(result), "#device-message");
      event.target.reset();
      if (afterSuccess) await afterSuccess(result);
    } catch (error) {
      notify(error.message, "#device-message");
    }
  });
};

bindPostForm(
  "#sensor-form",
  "/inventory/sensors",
  () => ({
    device_id: $("#sensor-device-id").value,
    crop_id: $("#sensor-crop-id").value,
    variable: $("#sensor-variable").value,
    unit: $("#sensor-unit").value,
  }),
  (result) => `Sensor asignado: ${result.id}`,
);
bindPostForm(
  "#threshold-form",
  "/inventory/thresholds",
  () => ({
    crop_id: $("#threshold-crop-id").value,
    variable: $("#threshold-variable").value,
    minimum: Number($("#threshold-min").value),
    maximum: Number($("#threshold-max").value),
    active: true,
  }),
  (result) => `Regla de umbral creada: ${result.id}`,
);

$("#threshold-update-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await api(`/inventory/thresholds/${$("#threshold-id").value}`, {
      method: "PUT",
      body: JSON.stringify({
        minimum: Number($("#threshold-update-min").value),
        maximum: Number($("#threshold-update-max").value),
        active: $("#threshold-active").value === "true",
      }),
    });
    notify("Regla de umbral actualizada", "#device-message");
  } catch (error) {
    notify(error.message, "#device-message");
  }
});

$("#device-deactivate-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await api(`/inventory/devices/${$("#device-deactivate-id").value}`, { method: "DELETE" });
    notify("Dispositivo desactivado; su historial se conserva", "#device-message");
    event.target.reset();
  } catch (error) {
    notify(error.message, "#device-message");
  }
});

$("#order-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const orderId = $("#order-id").value;
  const payload = {
    product_name: $("#order-product").value,
    quantity: Number($("#order-quantity").value),
    quantity_unit: $("#order-unit").value,
    delivery_address: $("#order-address").value,
    notes: $("#order-notes").value || null,
  };
  if (!orderId && activeRole === "Administrador" && $("#order-customer-id").value) {
    payload.customer_id = $("#order-customer-id").value;
  }
  try {
    const result = await api(orderId ? `/orders/${orderId}` : "/orders", {
      method: orderId ? "PUT" : "POST",
      body: JSON.stringify(payload),
    });
    notify(orderId ? "Pedido actualizado" : `Solicitud creada: ${result.id}`, "#order-message");
    resetOrderForm();
    await refreshOrders();
  } catch (error) {
    notify(error.message, "#order-message");
  }
});

$("#order-cancel-edit").addEventListener("click", resetOrderForm);
$("#order-rows").addEventListener("click", async (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  if (button.dataset.editOrder) {
    const order = cachedOrders.find((item) => item.id === button.dataset.editOrder);
    if (!order) return;
    $("#order-id").value = order.id;
    $("#order-product").value = order.product_name;
    $("#order-quantity").value = order.quantity;
    $("#order-unit").value = order.quantity_unit;
    $("#order-address").value = order.delivery_address;
    $("#order-notes").value = order.notes || "";
    if (activeRole === "Administrador") $("#order-customer-id").value = order.customer_id;
    $("#order-submit").textContent = "Guardar pedido";
    $("#order-cancel-edit").classList.remove("d-none");
    $("#order-product").focus();
    return;
  }
  if (button.dataset.cancelOrder) {
    try {
      await api(`/orders/${button.dataset.cancelOrder}`, { method: "DELETE" });
      notify("Pedido cancelado", "#order-message");
      await refreshOrders();
    } catch (error) {
      notify(error.message, "#order-message");
    }
    return;
  }
  if (button.dataset.updateOrderStatus) {
    const orderId = button.dataset.updateOrderStatus;
    const status = $(`[data-order-status="${orderId}"]`).value;
    try {
      await api(`/orders/${orderId}/status`, { method: "PATCH", body: JSON.stringify({ status }) });
      notify("Estado del pedido actualizado", "#order-message");
      await refreshOrders();
    } catch (error) {
      notify(error.message, "#order-message");
    }
  }
});

$("#allocation-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const allocationId = $("#allocation-id").value;
  const current = cachedAllocations.find((item) => item.id === allocationId);
  const status = $("#allocation-status").value;
  try {
    let allocation;
    if (allocationId) {
      allocation = await api(`/allocations/${allocationId}`, {
        method: "PUT",
        body: JSON.stringify({
          quantity: Number($("#allocation-quantity").value),
          estimated_delivery: $("#allocation-delivery").value || null,
        }),
      });
      if (current && current.status !== status) {
        await api(`/allocations/${allocationId}/status`, {
          method: "PATCH",
          body: JSON.stringify({ status }),
        });
      }
      notify("Asignación actualizada", "#allocation-message");
    } else {
      allocation = await api("/allocations", {
        method: "POST",
        body: JSON.stringify({
          customer_id: $("#allocation-customer-id").value,
          crop_id: $("#allocation-crop-id").value,
          order_id: $("#allocation-order-id").value || null,
          quantity: Number($("#allocation-quantity").value),
          estimated_delivery: $("#allocation-delivery").value || null,
        }),
      });
      if (status !== "reserved") {
        await api(`/allocations/${allocation.id}/status`, {
          method: "PATCH",
          body: JSON.stringify({ status }),
        });
      }
      notify(`Lote asignado: ${allocation.product_name}`, "#allocation-message");
    }
    resetAllocationForm();
    await refreshAllocations();
  } catch (error) {
    notify(error.message, "#allocation-message");
  }
});

$("#allocation-cancel-edit").addEventListener("click", resetAllocationForm);
$("#admin-allocation-rows").addEventListener("click", async (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  if (button.dataset.editAllocation) {
    const allocation = cachedAllocations.find((item) => item.id === button.dataset.editAllocation);
    if (!allocation) return;
    $("#allocation-id").value = allocation.id;
    $("#allocation-customer-id").value = allocation.customer_id;
    $("#allocation-crop-id").value = allocation.crop_id;
    $("#allocation-order-id").value = allocation.order_id || "";
    $("#allocation-quantity").value = allocation.quantity;
    $("#allocation-delivery").value = allocation.estimated_delivery || "";
    $("#allocation-status").value = allocation.status;
    $("#allocation-submit").textContent = "Guardar asignación";
    $("#allocation-cancel-edit").classList.remove("d-none");
    $("#allocation-quantity").focus();
    return;
  }
  if (button.dataset.deleteAllocation) {
    try {
      await api(`/allocations/${button.dataset.deleteAllocation}`, { method: "DELETE" });
      notify("Asignación eliminada y existencia devuelta", "#allocation-message");
      await refreshAllocations();
    } catch (error) {
      notify(error.message, "#allocation-message");
    }
    return;
  }
  if (button.dataset.updateAllocationStatus) {
    const allocationId = button.dataset.updateAllocationStatus;
    const status = $(`[data-allocation-status="${allocationId}"]`).value;
    try {
      await api(`/allocations/${allocationId}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      notify("Estado del lote actualizado", "#allocation-message");
      await refreshAllocations();
    } catch (error) {
      notify(error.message, "#allocation-message");
    }
  }
});

$("#allocation-rows").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-detail-allocation]");
  if (!button) return;
  try {
    const allocation = await api(`/allocations/${button.dataset.detailAllocation}`);
    showAllocationDetails(allocation);
  } catch (error) {
    notify(error.message, "#order-message");
  }
});

$("#allocation-detail-close").addEventListener("click", () => $("#allocation-detail").close());

function loadRecoveryTokenFromHash() {
  if (!window.location.hash.startsWith("#reset=")) return;
  try {
    const token = decodeURIComponent(window.location.hash.slice("#reset=".length));
    if (!token) return;
    $("#recovery-token").value = token;
    $("#recovery-details").open = true;
  } catch {
    notify("El enlace de recuperación no contiene un token válido.", "#login-message");
  }
}

loadRecoveryTokenFromHash();

if (auth.getToken()) showApp();
