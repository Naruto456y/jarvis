/* Дизайн интерфейса Джарвиса: настройки -> CSS-переменные. Общий для index.html и design.html.
   Здесь только то, что стиль Naru даёт менять: цвета и углы он задаёт сам (naru.css). */
const DESIGN_DEFAULTS = {
  titleSize: 40,          // размер главного заголовка, px
  sideWidth: 1.25,        // ширина боковых панелей (fr; центр = 2)
};

function applyDesign(d, root) {
  d = Object.assign({}, DESIGN_DEFAULTS, d || {});
  const st = (root || document.documentElement).style;
  st.setProperty('--title-size', d.titleSize + 'px');
  st.setProperty('--side-l', d.sideWidth + 'fr');
  st.setProperty('--side-r', d.sideWidth + 'fr');
  return d;
}
