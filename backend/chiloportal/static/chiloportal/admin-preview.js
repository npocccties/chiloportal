/*
 * ラベル・NEW の見本を、保存する前に、選んだ色と入力した文字で見せる。
 *
 * <span class="chiloportal-label chiloportal-label--red"
 *       data-preview-color="id_color" data-preview-text="id_name" data-preview-placeholder="ラベル">…</span>
 * data-preview-color: 色を選ぶ欄の id。data-preview-text: 表示する文字を入れる欄の id（なければ文字は変えない）
 */
"use strict";
document.addEventListener("DOMContentLoaded", () => {
  for (const sample of document.querySelectorAll("[data-preview-color]")) {
    const colorInput = document.getElementById(sample.dataset.previewColor);
    if (colorInput) {
      colorInput.addEventListener("change", () => {
        for (const name of [...sample.classList]) {
          if (name.startsWith("chiloportal-label--")) sample.classList.remove(name);
        }
        sample.classList.add(`chiloportal-label--${colorInput.value}`);
      });
    }
    const textInput = sample.dataset.previewText && document.getElementById(sample.dataset.previewText);
    if (textInput) {
      textInput.addEventListener("input", () => {
        sample.textContent = textInput.value.trim() || sample.dataset.previewPlaceholder || "";
      });
    }
  }
});
