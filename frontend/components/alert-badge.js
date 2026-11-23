export function alertBadge(severity) {
  const labels = { critical: ["🔴", "Crítica"], warning: ["⚠", "Advertencia"], normal: ["✔", "Normal"] };
  const [icon, label] = labels[severity] || ["⏸", "Sin datos"];
  return `<span class="badge badge-${severity}" role="status">${icon} ${label}</span>`;
}
