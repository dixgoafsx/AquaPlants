export function statusCard(title, value, status, icon = "✔") {
  const article = document.createElement("article");
  article.className = "status-card";
  const iconElement = document.createElement("span");
  iconElement.className = "status-icon";
  iconElement.setAttribute("aria-hidden", "true");
  iconElement.textContent = icon;
  const content = document.createElement("div");
  const heading = document.createElement("h3");
  heading.textContent = title;
  const valueElement = document.createElement("p");
  valueElement.textContent = value;
  const statusElement = document.createElement("small");
  statusElement.textContent = status;
  content.append(heading, valueElement, statusElement);
  article.append(iconElement, content);
  return article;
}
