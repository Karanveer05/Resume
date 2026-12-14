// Scale the A4 iframes (794px wide) to fit their .sheet box.
function fitSheets() {
  document.querySelectorAll(".sheet iframe").forEach(function (frame) {
    var box = frame.parentElement;
    frame.style.transform = "scale(" + box.clientWidth / 794 + ")";
  });
}
window.addEventListener("resize", fitSheets);
document.addEventListener("DOMContentLoaded", fitSheets);
fitSheets();

// Repeating entries (education, experience...): clone the <template>, remove blocks.
document.addEventListener("click", function (e) {
  var add = e.target.closest("[data-add]");
  if (add) {
    var tpl = document.getElementById(add.dataset.add);
    var list = document.getElementById(add.dataset.list);
    list.appendChild(tpl.content.cloneNode(true));
    var first = list.lastElementChild.querySelector("input, textarea");
    if (first) first.focus();
  }
  var rm = e.target.closest("[data-remove]");
  if (rm) {
    rm.closest(".entry").remove();
  }
});

// Finish step: clicking a template swaps the big preview and the download link.
document.addEventListener("change", function (e) {
  if (e.target.name === "template" && e.target.closest(".picker")) {
    var big = document.getElementById("big-preview");
    if (big) big.src = big.dataset.base + "?template=" + e.target.value;
    var dl = document.getElementById("download-link");
    if (dl) dl.href = dl.dataset.base + "?template=" + e.target.value;
  }
  if (e.target.id === "photo" && e.target.files && e.target.files[0]) {
    var img = document.getElementById("photo-preview");
    if (img) { img.src = URL.createObjectURL(e.target.files[0]); img.hidden = false; }
  }
});
