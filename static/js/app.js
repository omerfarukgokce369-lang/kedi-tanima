(() => {
  const uploadZone = document.getElementById("uploadZone");
  const fileInput = document.getElementById("fileInput");
  const selectBtn = document.getElementById("selectBtn");
  const uploadPreview = document.getElementById("uploadPreview");
  const uploadContent = uploadZone.querySelector(".upload-content");
  const previewImg = document.getElementById("previewImg");
  const cancelBtn = document.getElementById("cancelBtn");
  const analyzeBtn = document.getElementById("analyzeBtn");
  const analyzeSpinner = document.getElementById("analyzeSpinner");
  const alertBox = document.getElementById("alertBox");
  const sortSelect = document.getElementById("sortSelect");
  const categoryFilter = document.getElementById("categoryFilter");
  const clearAllBtn = document.getElementById("clearAllBtn");
  const catGrid = document.getElementById("catGrid");
  const emptyState = document.getElementById("emptyState");
  const statsBar = document.getElementById("statsBar");
  const statCount = document.getElementById("statCount");
  const statAvgAge = document.getElementById("statAvgAge");
  const statTopBreed = document.getElementById("statTopBreed");
  const statTopCategory = document.getElementById("statTopCategory");
  const statAvgWeight = document.getElementById("statAvgWeight");

  let selectedFile = null;

  function showAlert(message, type = "error") {
    alertBox.textContent = message;
    alertBox.className = `alert ${type}`;
    alertBox.classList.remove("hidden");
    setTimeout(() => alertBox.classList.add("hidden"), 5000);
  }

  function resetUpload() {
    selectedFile = null;
    fileInput.value = "";
    uploadPreview.classList.add("hidden");
    uploadContent.classList.remove("hidden");
    previewImg.src = "";
  }

  function handleFile(file) {
    if (!file || !file.type.startsWith("image/")) {
      showAlert("Lütfen geçerli bir görüntü dosyası seçin.");
      return;
    }
    selectedFile = file;
    previewImg.src = URL.createObjectURL(file);
    uploadContent.classList.add("hidden");
    uploadPreview.classList.remove("hidden");
  }

  selectBtn.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", (e) => handleFile(e.target.files[0]));
  cancelBtn.addEventListener("click", resetUpload);

  uploadZone.addEventListener("dragover", (e) => {
    e.preventDefault();
    uploadZone.classList.add("dragover");
  });

  uploadZone.addEventListener("dragleave", () => {
    uploadZone.classList.remove("dragover");
  });

  uploadZone.addEventListener("drop", (e) => {
    e.preventDefault();
    uploadZone.classList.remove("dragover");
    handleFile(e.dataTransfer.files[0]);
  });

  analyzeBtn.addEventListener("click", async () => {
    if (!selectedFile) return;

    analyzeBtn.disabled = true;
    analyzeSpinner.classList.remove("hidden");

    const formData = new FormData();
    formData.append("photo", selectedFile);

    try {
      const res = await fetch("/api/analyze", { method: "POST", body: formData });
      const data = await res.json();

      if (!data.success) {
        showAlert(data.error || "Analiz başarısız oldu.");
        return;
      }

      showAlert(`${data.cat.breed_name_tr} başarıyla tanımlandı!`, "success");
      resetUpload();
      await loadCats();
    } catch {
      showAlert("Sunucuya bağlanılamadı. Uygulamanın çalıştığından emin olun.");
    } finally {
      analyzeBtn.disabled = false;
      analyzeSpinner.classList.add("hidden");
    }
  });

  function parseSortValue(value) {
    const [sort, order] = value.split("-");
    return { sort, order };
  }

  async function loadCats() {
    const { sort, order } = parseSortValue(sortSelect.value);
    const category = categoryFilter.value;
    const params = new URLSearchParams({ sort, order });
    if (category) params.set("category", category);
    try {
      const res = await fetch(`/api/cats?${params}`);
      const data = await res.json();
      renderCats(data.cats || []);
      updateStats(data.cats || []);
    } catch {
      showAlert("Kediler yüklenemedi.");
    }
  }

  function updateStats(cats) {
    if (cats.length === 0) {
      statsBar.classList.add("hidden");
      return;
    }

    statsBar.classList.remove("hidden");
    statCount.textContent = cats.length;

    const avgAge =
      cats.reduce((sum, c) => sum + (c.estimated_age_years || 0), 0) / cats.length;
    statAvgAge.textContent = `${avgAge.toFixed(1)} yıl`;

    const breedCounts = {};
    cats.forEach((c) => {
      const b = c.breed_name_tr || "Bilinmeyen";
      breedCounts[b] = (breedCounts[b] || 0) + 1;
    });
    const topBreed = Object.entries(breedCounts).sort((a, b) => b[1] - a[1])[0];
    statTopBreed.textContent = topBreed ? topBreed[0] : "—";

    const categoryCounts = {};
    cats.forEach((c) => {
      const cat = c.category_label || "Bilinmeyen";
      categoryCounts[cat] = (categoryCounts[cat] || 0) + 1;
    });
    const topCategory = Object.entries(categoryCounts).sort((a, b) => b[1] - a[1])[0];
    statTopCategory.textContent = topCategory ? topCategory[0] : "—";

    const avgWeight =
      cats.reduce((sum, c) => sum + (c.estimated_weight_kg || 0), 0) / cats.length;
    statAvgWeight.textContent = cats.length ? `${avgWeight.toFixed(1)} kg` : "—";
  }

  function renderCats(cats) {
    if (cats.length === 0) {
      catGrid.innerHTML = "";
      catGrid.appendChild(emptyState);
      emptyState.classList.remove("hidden");
      return;
    }

    emptyState.classList.add("hidden");
    catGrid.innerHTML = cats
      .map(
        (cat) => `
      <article class="cat-card" data-id="${cat.id}">
        <div class="cat-card-header">
          <span class="rank-badge">#${cat.rank}</span>
          <span class="confidence-badge">%${cat.confidence_percent} güven</span>
          <img src="/uploads/${cat.filename}" alt="${cat.breed_name_tr}" loading="lazy">
        </div>
        <div class="cat-card-body">
          <div class="category-banner chip-category-${cat.category || 'evcil_kedi'}">
            ${escapeHtml(cat.category_icon || "🐱")} ${escapeHtml(cat.category_label || "Evcil Kedi")}
          </div>
          <h3 class="cat-name">${escapeHtml(cat.breed_name_tr)}</h3>
          <div class="cat-meta">
            <span class="chip chip-age">${cat.estimated_age_years} yaş (tahmini)</span>
            <span class="chip chip-weight">${cat.estimated_weight_kg ?? "—"} kg</span>
            <span class="chip chip-health">${cat.health_checkup_label || "Yılda 1 kez"} kontrol</span>
            <span class="chip chip-stage">${escapeHtml(cat.life_stage_label)}</span>
            <span class="chip chip-avg">Ort. ${cat.avg_age_years} yıl yaşar</span>
            ${cat.coat_label ? `<span class="chip chip-coat">${escapeHtml(cat.coat_label)}</span>` : ""}
          </div>
          <div class="info-block info-highlight">
            <h4>Sağlık & Kilo</h4>
            <ul>
              <li><strong>Tahmini kilo:</strong> ${cat.estimated_weight_kg ?? "—"} kg (normal aralık: ${cat.weight_range_kg ? cat.weight_range_kg.join("–") : "—"} kg)</li>
              <li><strong>Veteriner kontrolü:</strong> ${escapeHtml(cat.health_checkup_label || "Yılda 1 kez")} — ${escapeHtml(cat.health_checkup_interval || "yılda bir")}</li>
              <li>${escapeHtml(cat.health_checkup_note || "Düzenli sağlık kontrolü önerilir.")}</li>
            </ul>
          </div>
          ${
            cat.categories && cat.categories.length > 0
              ? `<div class="info-block">
            <h4>Kedi Grupları</h4>
            <div class="category-tags">
              ${cat.categories
                .map(
                  (c) =>
                    `<span class="chip chip-group chip-group-${c.key}">${escapeHtml(c.icon)} ${escapeHtml(c.label)}</span>`
                )
                .join("")}
            </div>
          </div>`
              : ""
          }
          ${
            cat.category_description
              ? `<div class="info-block">
            <h4>Grup Açıklaması</h4>
            <p class="category-desc">${escapeHtml(cat.category_description)}</p>
          </div>`
              : ""
          }
          <div class="info-block">
            <h4>Ne Tüketir?</h4>
            <ul>
              ${(cat.diet || []).map((d) => `<li>${escapeHtml(d)}</li>`).join("")}
            </ul>
          </div>
          ${
            cat.predictions && cat.predictions.length > 1
              ? `<div class="info-block">
            <h4>Alternatif Irklar</h4>
            <ul>
              ${cat.predictions
                .slice(1, 4)
                .map(
                  (p) =>
                    `<li>${escapeHtml(p.breed_key)} (%${(p.confidence * 100).toFixed(0)})</li>`
                )
                .join("")}
            </ul>
          </div>`
              : ""
          }
        </div>
        <div class="cat-card-footer">
          <button type="button" class="btn-delete" data-delete="${cat.id}">Sil</button>
        </div>
      </article>
    `
      )
      .join("");

    catGrid.querySelectorAll("[data-delete]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = btn.dataset.delete;
        if (!confirm("Bu kediyi listeden kaldırmak istiyor musunuz?")) return;
        await fetch(`/api/cats/${id}`, { method: "DELETE" });
        await loadCats();
      });
    });
  }

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
  }

  sortSelect.addEventListener("change", loadCats);
  categoryFilter.addEventListener("change", loadCats);

  clearAllBtn.addEventListener("click", async () => {
    if (!confirm("Tüm kediler silinecek. Emin misiniz?")) return;
    await fetch("/api/cats", { method: "DELETE" });
    await loadCats();
  });

  loadCats();
})();
