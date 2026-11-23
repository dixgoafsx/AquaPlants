export function renderTimeSeries(canvas, points, normalRange) {
  if (!window.Chart) return;
  const sorted = [...points].reverse();
  new window.Chart(canvas, {
    type: "line",
    data: {
      labels: sorted.map((point) => new Date(point.timestamp).toLocaleString()),
      datasets: [
        { label: "Medición", data: sorted.map((point) => point.valor), borderColor: "#1F6FB2", tension: 0.25 },
        ...(normalRange ? [
          { label: "Mínimo normal", data: sorted.map(() => normalRange.minimum), borderColor: "transparent", pointRadius: 0, fill: false },
          { label: "Rango normal", data: sorted.map(() => normalRange.maximum), borderColor: "transparent", backgroundColor: "rgba(46,125,50,.14)", pointRadius: 0, fill: "-1" },
        ] : []),
      ],
    },
    options: { responsive: true, maintainAspectRatio: false, scales: { x: { ticks: { maxTicksLimit: 8 } } } },
  });
}
