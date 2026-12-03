// "Kopyala" butonları: data-copy içindeki metni panoya kopyalar.
document.addEventListener("click", async (event) => {
  const btn = event.target.closest("[data-copy]");
  if (!btn) return;
  const text = btn.getAttribute("data-copy");
  try {
    await navigator.clipboard.writeText(text);
  } catch (e) {
    const area = document.createElement("textarea");
    area.value = text;
    document.body.appendChild(area);
    area.select();
    document.execCommand("copy");
    area.remove();
  }
  const old = btn.textContent;
  btn.textContent = "Kopyalandı ✓";
  setTimeout(() => (btn.textContent = old), 1500);
});

// Ürün grubu düğmeleri: arama kelimesini ve şehir/ilçeyi forma doldurur.
document.addEventListener("click", (event) => {
  const chip = event.target.closest("[data-fill-keyword], [data-fill-city]");
  if (!chip) return;
  const kw = chip.getAttribute("data-fill-keyword");
  if (kw !== null) document.getElementById("id_keyword").value = kw;
  const city = chip.getAttribute("data-fill-city");
  if (city !== null) {
    document.getElementById("id_city").value = city;
    document.getElementById("id_district").value = chip.getAttribute("data-fill-district") || "";
  }
  chip.parentElement.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
  chip.classList.add("active");
});
