// Frontend REST client. The API runs separately on port 8000.
const API_BASE = `${window.location.protocol}//${window.location.hostname}:8000/api`;

const LABELS = {
  bloom: {
    REMEMBER: 'Nhận biết',
    UNDERSTAND: 'Thông hiểu',
    APPLY: 'Vận dụng',
    APPLY_HIGH: 'Vận dụng cao',
  },
  difficulty: {
    EASY: 'Dễ',
    MEDIUM: 'Trung bình',
    HARD: 'Khó',
  },
};

const questionForm = document.getElementById('question-form');
const searchForm = document.getElementById('search-form');
const apiStatus = document.getElementById('api-status');
const questionType = document.getElementById('question-type');
const choiceFields = document.getElementById('multiple-choice-fields');
const essayAnswerField = document.getElementById('essay-answer-field');
const subjectForm = document.getElementById('subject-form');
const subjectSelect = document.getElementById('subject-select');
const questionEditor = document.getElementById('question-editor');

let currentImportPreview = null;
let activeExamBatchId = null;
let proposedExamMatrix = null;
let proposedExamSignature = null;
let bankPage = 1;
const BANK_PAGE_SIZE = 50;
const SEARCH_LIMIT = 20;

async function apiRequest(path, { timeoutMs = 15000, ...options } = {}) {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);

  try {
    const fetcher = window.AuthClient ? window.AuthClient.authFetch.bind(window.AuthClient) : fetch;
    const response = await fetcher(`${API_BASE}${path}`, {
      ...options,
      signal: controller.signal,
      headers: {
        'Content-Type': 'application/json',
        ...(options.headers || {}),
      },
    });

    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      const errorMessage = body.error?.message || body.detail;
      const validationDetails = body.error?.details || [];
      const detailMessage = validationDetails
        .map((item) => {
          if (item.field) return `${item.field}: ${item.message || ''}`;
          if (item.cell) {
            const cell = item.cell;
            const blockedLabels = {
              same_shift: 'đã dùng/giữ chỗ trong ca này',
              same_session: 'đã dùng/giữ chỗ trong đợt này',
              cooldown: 'đang trong thời gian chờ',
            };
            const blocked = Object.entries(item.blocked || {})
              .map(([reason, count]) => count ? `${count} ${blockedLabels[reason] || reason}` : '')
              .filter(Boolean)
              .join(', ');
            const stock = item.in_bank === undefined ? '' : item.stored_questions === item.in_bank
              ? `; kho có ${item.in_bank} câu độc lập`
              : `; kho có ${item.stored_questions} câu (${item.in_bank} câu độc lập sau khi gộp bản trùng)`;
            const blockText = blocked ? `; bị chặn: ${blocked}` : '';
            return `${cell.chapter || ''} – ${cell.bloom || ''} – ${cell.difficulty || ''}: cần ${item.needed ?? '?'}, dùng được ${item.available ?? '?'}${stock}${blockText}`;
          }
          if (item.dimension) return `${item.dimension} ${item.key}: cần ${item.needed}, có ${item.available}`;
          return item.message || '';
        })
        .filter(Boolean)
        .join('; ');

      throw new Error(
        [errorMessage, detailMessage].filter(Boolean).join(' ')
          || `API trả về lỗi ${response.status}`,
      );
    }

    if (response.status === 204) return null;
    return await response.json();
  } catch (error) {
    if (error.name === 'AbortError') {
      apiStatus.textContent = 'API phản hồi chậm';
      apiStatus.classList.remove('ok');
      throw new Error(`API phản hồi quá ${Math.round(timeoutMs / 1000)} giây. Hãy thử lại.`);
    }
    if (error instanceof TypeError) {
      apiStatus.textContent = 'API mất kết nối';
      apiStatus.classList.remove('ok');
      throw new Error('Không liên lạc được với API. Kiểm tra máy chủ rồi thử lại.');
    }
    throw error;
  } finally {
    window.clearTimeout(timeoutId);
  }
}

function escapeHtml(value = '') {
  const replacements = {
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  };

  return String(value).replace(/[&<>"']/g, (character) => replacements[character]);
}

function readForm(form) {
  if (!(form instanceof HTMLFormElement)) {
    throw new TypeError('Không tìm thấy biểu mẫu hợp lệ trên trang.');
  }

  return Object.fromEntries(new FormData(form).entries());
}

function setMessage(element, message, isError = false) {
  element.textContent = message;
  element.classList.toggle('error', isError);
}

function setFormBusy(form, isBusy) {
  const submitButton = form.querySelector('button[type="submit"]');
  if (!submitButton) return;

  submitButton.disabled = isBusy;
  submitButton.setAttribute('aria-busy', String(isBusy));
}

async function loadSubjects() {
  const subjects = await apiRequest('/subjects');
  const options = subjects.map((subject) =>
    `<option value="${escapeHtml(subject.code)}" data-name="${escapeHtml(subject.name)}">${escapeHtml(subject.code)} · ${escapeHtml(subject.name)}</option>`
  ).join('');

  subjectSelect.innerHTML = '<option value="">Chọn môn học…</option>' + options;
  document.getElementById('search-subject').innerHTML =
    '<option value="">Tất cả môn</option>' + options;

  document.getElementById('bank-subject').innerHTML = '<option value="">Tất cả môn</option>' + options;
  const examSubject = document.getElementById('exam-subject');
  if (examSubject) {
    examSubject.innerHTML = subjects.map((subject) =>
      `<option value="${escapeHtml(subject.code)}">${escapeHtml(subject.code)} · ${escapeHtml(subject.name)}</option>`
    ).join('');
    updateQualityNote();
  }
}

function selectSubject(subject) {
  questionForm.elements.subject.value = subject.code;
  document.getElementById('selected-subject-name').textContent =
    `${subject.code} · ${subject.name}`;
  questionEditor.classList.remove('hidden');
  document.getElementById('subject-message').textContent = '';
  loadQuestionMetadata(subject.code).catch((error) => {
    setMessage(document.getElementById('subject-message'), error.message, true);
  });
}

async function loadQuestionMetadata(subjectCode) {
  const metadata = await apiRequest(
    `/metadata?subject=${encodeURIComponent(subjectCode)}`
  );

  document.getElementById('chapter-options').innerHTML = metadata.chapters
    .map((value) => `<option value="${escapeHtml(value)}"></option>`)
    .join('');

  document.getElementById('clo-options').innerHTML = metadata.clos
    .map((value) => `<option value="${escapeHtml(value)}"></option>`)
    .join('');
}

async function loadSearchMetadata() {
  const code = document.getElementById('search-subject').value;
  const query = code ? `?subject=${encodeURIComponent(code)}` : '';
  const metadata = await apiRequest(`/metadata${query}`);

  document.getElementById('search-chapter-options').innerHTML = '<option value="">Tất cả chương</option>' + metadata.chapters
    .map((value) => `<option value="${escapeHtml(value)}"></option>`)
    .join('');

  document.getElementById('search-clo-options').innerHTML = '<option value="">Tất cả CLO</option>' + metadata.clos
    .map((value) => `<option value="${escapeHtml(value)}"></option>`)
    .join('');
}

document.getElementById('search-subject')
  .addEventListener('change', loadSearchMetadata);

document.getElementById('use-subject').addEventListener('click', () => {
  const option = subjectSelect.selectedOptions[0];

  if (!option?.value) {
    document.getElementById('subject-message').textContent =
      'Hãy chọn môn học trước.';
    return;
  }

  selectSubject({ code: option.value, name: option.dataset.name });
});

document.getElementById('change-subject').addEventListener('click', () => {
  questionEditor.classList.add('hidden');
  questionForm.elements.subject.value = '';
});

subjectForm.addEventListener('submit', async (event) => {
  event.preventDefault();

  const message = document.getElementById('subject-message');
  const values = readForm(subjectForm);

  try {
    const subject = await apiRequest('/subjects', {
      method: 'POST',
      body: JSON.stringify({ code: values.code, name: values.name }),
    });

    await loadSubjects();
    subjectSelect.value = subject.code;
    selectSubject(subject);
    subjectForm.reset();
    message.textContent = `Đã chọn môn ${subject.name}.`;
  } catch (error) {
    setMessage(message, error.message, true);
  }
});

function updateQuestionTypeFields() {
  const multipleChoice = questionType.value === 'MULTIPLE_CHOICE';

  choiceFields.classList.toggle('hidden', !multipleChoice);
  essayAnswerField.classList.toggle('hidden', multipleChoice);

  ['option_a', 'option_b', 'option_c', 'option_d'].forEach((name) => {
    questionForm.elements[name].required = multipleChoice;
  });

  questionForm.querySelector('[name="correct_option"]').required = multipleChoice;
  questionForm.elements.answer.required = !multipleChoice;
}

questionType.addEventListener('change', updateQuestionTypeFields);
updateQuestionTypeFields();

function questionCard(question, showScores = true, detailEnabled = false) {
  const metadata = [
    question.subject_name || question.subject,
    question.chapter,
    question.clo,
    LABELS.bloom[question.bloom] || question.bloom,
    LABELS.difficulty[question.difficulty] || question.difficulty,
  ].filter((value) => value && value !== 'null');

  const chips =
    `<div class="metadata-line">${escapeHtml(metadata.join(' · '))}</div>`;

  const score = showScores && question.similarity !== undefined
    ? `<span class="score ${
        question.relation === 'VERY_SIMILAR'
          ? 'score-high'
          : question.relation === 'RELATED'
            ? 'score-medium'
            : 'score-low'
      }">
        Tương đồng ${(question.similarity * 100).toFixed(1)}% ·
        Hạng kết hợp ${(question.relevance * 100).toFixed(1)}%
      </span>`
    : '';

  return `
    <article ${detailEnabled && new URLSearchParams(location.search).get("embedded") === "1" ? `class="result compact-result question-clickable" role="button" tabindex="0" data-review-id="${Number(question.id)}"` : `class="result compact-result"`}>
      <div class="result-top">
        <div class="chips">${chips}</div>
        ${score}
      </div>
      <p>${escapeHtml(question.content)}</p>
      ${String(question.content).trim().toLocaleLowerCase('vi').startsWith('về nội dung «') && String(question.content).toLocaleLowerCase('vi').includes('mô tả nào phù hợp') ? '<span class="quality-flag">Cần rà soát câu theo khuôn</span>' : ''}
      ${detailEnabled && new URLSearchParams(location.search).get("embedded") === "1" ? `<span class="question-detail-button">Xem đáp án và chi tiết →</span>` : ""}
    </article>
  `;
}

function bytesToBase64(bytes) {
  let binary = '';
  const chunkSize = 0x8000;

  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + chunkSize));
  }

  return btoa(binary);
}

function csvField(value) {
  let text = value == null ? '' : String(value);

  // Chặn dữ liệu CSV bị hiểu nhầm thành công thức trong Excel.
  if (/^[\s\u0000-\u001f]*[=+@-]/.test(text)) {
    text = `'${text}`;
  }

  return `"${text.replaceAll('"', '""')}"`;
}

function exportImportReport(preview) {
  if (!preview?.rows?.length) return;

  const headers = [
    'Môn', 'Tên file', 'Dòng nhập', 'Mã câu nguồn', 'Trạng thái', 'Hợp lệ',
    'Lỗi kiểm tra', 'Câu hỏi nhập', 'Dòng trùng trong file', 'Mã câu khớp',
    'Câu gần nhất trong ngân hàng', 'STS (%)', 'STR (%)', 'Quan hệ',
  ];

  const subject = questionForm.elements.subject.value || '';
  const fileName =
    document.getElementById('question-import-file').files[0]?.name || '';
  const rows = [headers];

  for (const row of preview.rows) {
    const question = row.question;
    const matches = row.matches || [];
    const needsReview =
      matches.some((match) => match.relation === 'VERY_SIMILAR')
      || row.internal_duplicate_row != null;
    const status = !row.valid
      ? 'Cần sửa'
      : needsReview
        ? 'Cần xem xét trùng'
        : 'Có thể nhập';
    const candidates = matches.length ? matches : [null];

    for (const match of candidates) {
      rows.push([
        subject,
        fileName,
        row.row_number,
        row.source_question_id || '',
        status,
        row.valid ? 'Có' : 'Không',
        (row.errors || []).join(' | '),
        question?.content || '',
        row.internal_duplicate_row || '',
        match?.id ?? match?.question_id ?? '',
        match?.content || '',
        match?.similarity == null ? '' : (match.similarity * 100).toFixed(1),
        match?.relevance == null ? '' : (match.relevance * 100).toFixed(1),
        match?.relation || '',
      ]);
    }
  }

  const csv = rows.map((row) => row.map(csvField).join(',')).join('\r\n');
  const blob = new Blob(['\uFEFF', csv], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  const stamp = new Date().toISOString().replace(/[:.]/g, '-');

  link.href = url;
  link.download = `bao-cao-kiem-tra-trung-${stamp}.csv`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

document.getElementById('export-import-report').addEventListener('click', () => {
  exportImportReport(currentImportPreview);
});

function renderImportPreview(preview) {
  currentImportPreview = preview;
  document.getElementById('export-import-report').disabled =
    !preview?.rows?.length;

  const panel = document.getElementById('import-review');
  const summary = document.getElementById('import-summary');
  const rowsContainer = document.getElementById('import-rows');

  panel.classList.remove('hidden');
  summary.textContent =
    `${preview.total} dòng · ${preview.valid_count} hợp lệ · ` +
    `${preview.invalid_count} lỗi · ${preview.duplicate_count} có gợi ý gần nghĩa hoặc trùng trong file`;

  rowsContainer.innerHTML = preview.rows.map((row) => {
    const question = row.question;
    const heading = row.source_question_id
      ? `Dòng ${row.row_number} · ${escapeHtml(row.source_question_id)}`
      : `Dòng ${row.row_number}`;
    const questionText = question
      ? `<p class="import-question-text">${escapeHtml(question.content)}</p>`
      : '';
    const errors = row.errors.length
      ? `<ul class="import-errors">${row.errors
          .map((error) => `<li>${escapeHtml(error)}</li>`)
          .join('')}</ul>`
      : '';
    const internalDuplicate = row.internal_duplicate_row
      ? `<p class="import-duplicate-note">Nội dung trùng với dòng ${row.internal_duplicate_row} trong file.</p>`
      : '';
    const matches = row.matches.length
      ? `<div class="import-matches"><strong>Câu gần nghĩa trong ngân hàng</strong>${
          row.matches.slice(0, 3).map((match) => questionCard(match)).join('')
        }</div>`
      : '';
    const isHighDuplicate =
      row.matches.some((match) => match.relation === 'VERY_SIMILAR')
      || row.internal_duplicate_row != null;

    return `
      <article class="import-row ${row.valid ? '' : 'import-row-invalid'}">
        <label class="import-row-select">
          <input type="checkbox" data-import-row="${row.row_number}"
            ${row.valid && !isHighDuplicate ? 'checked' : ''}
            ${row.valid ? '' : 'disabled'}>
          <strong>${heading}</strong>
          <span>${row.valid
            ? (isHighDuplicate ? 'Cần xem xét trùng' : 'Có thể nhập')
            : 'Cần sửa'}</span>
        </label>
        ${questionText}${errors}${internalDuplicate}${matches}
      </article>
    `;
  }).join('');
}

document.getElementById('preview-question-import').addEventListener('click', async () => {
  const message = document.getElementById('import-message');
  const review = document.getElementById('import-review');
  const fileInput = document.getElementById('question-import-file');
  const file = fileInput.files[0];

  review.classList.add('hidden');
  currentImportPreview = null;

  if (!file) {
    setMessage(message, 'Hãy chọn file Excel .xlsx trước.', true);
    return;
  }

  if (!file.name.toLowerCase().endsWith('.xlsx')) {
    setMessage(message, 'Chỉ hỗ trợ file Excel .xlsx theo mẫu.', true);
    return;
  }

  if (file.size > 20 * 1024 * 1024) {
    setMessage(message, 'File vượt quá giới hạn 20 MB.', true);
    return;
  }

  const button = document.getElementById('preview-question-import');
  button.disabled = true;

  try {
    setMessage(message, 'Đang đọc và kiểm tra file…');
    const contentBase64 =
      bytesToBase64(new Uint8Array(await file.arrayBuffer()));

    const preview = await apiRequest('/questions/import/preview', {
      // Large workbooks need one embedding and duplicate lookup per valid row.
      timeoutMs: 300000,
      method: 'POST',
      body: JSON.stringify({
        subject: questionForm.elements.subject.value,
        file_name: file.name,
        content_base64: contentBase64,
      }),
    });

    renderImportPreview(preview);
    setMessage(message, 'Hãy rà soát các dòng lỗi và câu gần nghĩa trước khi lưu.');
  } catch (error) {
    setMessage(message, error.message, true);
  } finally {
    button.disabled = false;
  }
});

document.getElementById('commit-question-import').addEventListener('click', async () => {
  const message = document.getElementById('import-message');
  const selectedRows = [
    ...document.querySelectorAll('[data-import-row]:checked'),
  ].map((input) => Number(input.dataset.importRow));

  if (!currentImportPreview || selectedRows.length === 0) {
    setMessage(message, 'Chọn ít nhất một dòng hợp lệ để lưu.', true);
    return;
  }

  const button = document.getElementById('commit-question-import');
  button.disabled = true;

  try {
    setMessage(message, 'Đang lưu câu hỏi vào ngân hàng…');

    const result = await apiRequest('/questions/import/commit', {
      timeoutMs: 120000,
      method: 'POST',
      body: JSON.stringify({
        preview_id: currentImportPreview.preview_id,
        row_numbers: selectedRows,
      }),
    });

    currentImportPreview = null;
    document.getElementById('import-review').classList.add('hidden');
    document.getElementById('question-import-file').value = '';
    setMessage(message, `Đã lưu ${result.created_count} câu hỏi vào ngân hàng.`);
    bankPage = 1;
    await refreshQuestionBank();
  } catch (error) {
    setMessage(message, error.message, true);
  } finally {
    button.disabled = false;
  }
});

async function refreshQuestionBank() {
  const list = document.getElementById('bank-list');
  const count = document.getElementById('total-count');

  try {
    list.innerHTML = '<div class="empty">Đang tải ngân hàng câu hỏi…</div>';
    const result = await apiRequest(
      `/questions?page=${bankPage}&page_size=${BANK_PAGE_SIZE}&subject=${encodeURIComponent(document.getElementById('bank-subject').value)}`,
    );
    const questions = result.items || [];
    const totalPages = Math.max(1, result.total_pages || 1);
    if (bankPage > totalPages) {
      bankPage = totalPages;
      return refreshQuestionBank();
    }
    list.innerHTML = questions.length
      ? questions.map((question) => questionCard(question, false, true)).join('')
      : '<div class="empty">Chưa có câu hỏi. Hãy thêm câu đầu tiên.</div>';
    count.textContent = Number(result.total || 0).toLocaleString('vi-VN');
    renderBankPagination(totalPages, questions.length);
  } catch (error) {
    list.innerHTML = `<div class="empty">${escapeHtml(error.message)}</div>`;
  }
}

function renderBankPagination(totalPages, visibleCount) {
  const pages = new Set([1, totalPages]);
  for (let page = Math.max(1, bankPage - 2); page <= Math.min(totalPages, bankPage + 2); page += 1) pages.add(page);
  const orderedPages = [...pages].sort((a, b) => a - b);
  const pageButtons = [];
  orderedPages.forEach((page, index) => {
    if (index > 0 && page - orderedPages[index - 1] > 1) pageButtons.push('<span class="pagination-ellipsis" aria-hidden="true">…</span>');
    const current = page === bankPage;
    pageButtons.push(`<button class="page-number ${current ? 'current' : ''}" type="button" data-bank-page="${page}" aria-label="Chuyển đến trang ${page}" ${current ? 'aria-current="page"' : ''}>${page}</button>`);
  });
  const markup = `<button class="secondary pagination-arrow" type="button" data-bank-page="${bankPage - 1}" aria-label="Trang trước" ${bankPage <= 1 ? 'disabled' : ''}>‹</button><div class="pagination-pages">${pageButtons.join('')}</div><span class="pagination-status" aria-live="polite">Trang ${bankPage} / ${totalPages} · hiện ${visibleCount} câu</span><button class="secondary pagination-arrow" type="button" data-bank-page="${bankPage + 1}" aria-label="Trang sau" ${bankPage >= totalPages ? 'disabled' : ''}>›</button>`;
  document.getElementById('bank-pagination-top').innerHTML = markup;
  document.getElementById('bank-pagination-bottom').innerHTML = markup;
}

document.getElementById('bank-panel').addEventListener('click', (event) => {
  const button = event.target.closest('[data-bank-page]');
  if (!button || button.disabled) return;
  const requestedPage = Number(button.dataset.bankPage);
  if (!Number.isInteger(requestedPage) || requestedPage < 1 || requestedPage === bankPage) return;
  bankPage = requestedPage;
  const list = document.getElementById('bank-list');
  list.scrollTop = 0;
  list.scrollIntoView({ behavior: 'smooth', block: 'start' });
  refreshQuestionBank();
});

function showTopKResults(matches, message = '', loading = false) {
  const warning = document.getElementById('duplicate-warning');
  warning.classList.remove('hidden');

  if (loading) {
    warning.innerHTML =
      '<div class="topk-loading"><span class="loading-dot"></span>Đang tìm câu gần nghĩa…</div>';
  } else if (matches.length) {
    warning.innerHTML =
      `<div class="topk-summary"><strong>${matches.length} câu có liên quan</strong><span>Đang cập nhật khi bạn nhập</span></div>` +
      `<div class="topk-list${matches.length > 10 ? ' topk-scrollable' : ''}">` +
      matches.map((question) => questionCard(question)).join('') +
      '</div>';
  } else {
    warning.innerHTML =
      `<p class="topk-empty">${escapeHtml(message || 'Chưa có câu tương tự trong môn này.')}</p>`;
  }
}

async function findTopK(formData) {
  if (!formData.content.trim()) return [];

  return apiRequest('/search', {
    method: 'POST',
    body: JSON.stringify({
      query: formData.content,
      subject: formData.subject,
      limit: SEARCH_LIMIT,
    }),
  });
}

let topKTimer;
let topKRequestId = 0;

questionForm.elements.content.addEventListener('input', (event) => {
  document.getElementById('content-count').textContent =
    `${event.target.value.length.toLocaleString('vi-VN')} / 20.000`;

  const warning = document.getElementById('duplicate-warning');
  window.clearTimeout(topKTimer);
  const requestId = ++topKRequestId;
  const content = event.target.value.trim();

  if (!content || !questionForm.elements.subject.value) {
    warning.classList.remove('hidden');
    warning.innerHTML =
      `<p class="topk-empty">${!content
        ? 'Nhập câu hỏi để xem gợi ý tương tự.'
        : 'Chọn môn học để tìm câu tương tự.'}</p>`;
    return;
  }

  showTopKResults([], '', true);
  topKTimer = window.setTimeout(async () => {
    try {
      const matches = await findTopK(readForm(questionForm));
      if (requestId === topKRequestId) showTopKResults(matches);
    } catch (error) {
      if (requestId === topKRequestId) {
        showTopKResults([], `Không tải được gợi ý: ${error.message}`);
      }
    }
  }, 350);
});

async function persistQuestion(keepClassification = false) {
  const formData = readForm(questionForm);
  const payload = {
    content: formData.content,
    subject: formData.subject,
    question_type: formData.question_type,
    chapter: formData.chapter || null,
    clo: formData.clo || null,
    bloom: formData.bloom || null,
    difficulty: formData.difficulty || null,
  };

  if (formData.question_type === 'MULTIPLE_CHOICE') {
    payload.options = ['A', 'B', 'C', 'D'].map((label) => ({
      label,
      content: formData[`option_${label.toLowerCase()}`],
      is_correct: formData.correct_option === label,
    }));
  } else {
    payload.answer = formData.answer;
  }

  const created = await apiRequest('/questions', {
    method: 'POST',
    body: JSON.stringify(payload),
  });

  setMessage(document.getElementById('add-message'), `Đã lưu câu hỏi #${created.id}.`);

  const retained = keepClassification
    ? {
        subject: formData.subject,
        chapter: formData.chapter,
        clo: formData.clo,
        bloom: formData.bloom,
        difficulty: formData.difficulty,
        question_type: formData.question_type,
      }
    : { subject: formData.subject };

  questionForm.reset();
  Object.entries(retained).forEach(([key, value]) => {
    questionForm.elements[key].value = value;
  });

  updateQuestionTypeFields();
  document.getElementById('content-count').textContent = '0 / 20.000';
  showTopKResults([], 'Nhập câu hỏi để xem gợi ý tương tự.');
  bankPage = 1;
  await refreshQuestionBank();
  questionForm.elements.content.focus();
}

function askToSaveSimilar(matches) {
  const dialog = document.getElementById('duplicate-dialog');
  document.getElementById('duplicate-dialog-results').innerHTML = matches
    .filter((question) => question.relation === 'VERY_SIMILAR')
    .slice(0, 5)
    .map((question) => questionCard(question))
    .join('');

  dialog.showModal();

  return new Promise((resolve) => {
    const finish = (shouldSave) => {
      dialog.close();
      resolve(shouldSave);
    };

    document.getElementById('cancel-duplicate-save').onclick = () => finish(false);
    document.getElementById('confirm-duplicate-save').onclick = () => finish(true);
    dialog.oncancel = (event) => {
      event.preventDefault();
      finish(false);
    };
  });
}

questionForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  await submitQuestion(false);
});

document.getElementById('save-add-question')
  .addEventListener('click', () => submitQuestion(true));

async function submitQuestion(keepClassification) {
  if (questionForm.dataset.submitting === 'true') return;
  questionForm.dataset.submitting = 'true';
  document.querySelectorAll('.sticky-actions button')
    .forEach((button) => { button.disabled = true; });

  try {
    const formData = readForm(questionForm);
    if (!questionForm.reportValidity()) return;

    try {
      const matches = await findTopK(formData);
      if (matches.some((question) => question.relation === 'VERY_SIMILAR')) {
        const shouldSave = await askToSaveSimilar(matches);
        if (!shouldSave) {
          setMessage(
            document.getElementById('add-message'),
            'Đã hủy lưu. Câu hỏi vẫn được giữ để bạn chỉnh sửa.',
          );
          return;
        }
      }
    } catch (error) {
      setMessage(
        document.getElementById('add-message'),
        `Không kiểm tra được câu gần nghĩa: ${error.message}. Bạn vẫn có thể lưu.`,
        true,
      );
    }

    await persistQuestion(keepClassification);
  } catch (error) {
    setMessage(document.getElementById('add-message'), error.message, true);
  } finally {
    delete questionForm.dataset.submitting;
    document.querySelectorAll('.sticky-actions button')
      .forEach((button) => { button.disabled = false; });
  }
}

searchForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (searchForm.dataset.submitting === 'true') return;

  searchForm.dataset.submitting = 'true';
  setFormBusy(searchForm, true);
  const results = document.getElementById('search-results');

  try {
    const formData = readForm(searchForm);
    formData.query = formData.query.trim();

    ['subject', 'chapter', 'clo', 'bloom', 'difficulty'].forEach((key) => {
      if (typeof formData[key] === 'string') formData[key] = formData[key].trim();
      if (!formData[key]) delete formData[key];
    });

    results.innerHTML = '<div class="empty">Đang tìm kiếm…</div>';
    document.getElementById('print-search-results').disabled = true;
    const questions = await apiRequest('/search', {
      method: 'POST',
      body: JSON.stringify({ ...formData, limit: SEARCH_LIMIT }),
    });

    const activeFilters = ['subject', 'chapter', 'clo', 'bloom', 'difficulty']
      .filter((key) => formData[key])
      .map((key) => `${key}: ${formData[key]}`);
    results.innerHTML = questions.length
      ? `<div class="search-print-heading">
          <h3>Danh sách câu hỏi gần nghĩa</h3>
          <p><strong>Từ khóa:</strong> ${escapeHtml(formData.query)}</p>
          <p><strong>Bộ lọc:</strong> ${activeFilters.length ? escapeHtml(activeFilters.join(' · ')) : 'Không có'}</p>
          <p>${questions.length} câu gần nghĩa nhất</p>
        </div>${questions.map((question) => questionCard(question, true, true)).join('')}`
      : '<div class="empty">Không tìm thấy câu hỏi phù hợp.</div>';
    document.getElementById('print-search-results').disabled = questions.length === 0;
  } catch (error) {
    results.innerHTML = `<div class="empty">${escapeHtml(error.message)}</div>`;
  } finally {
    delete searchForm.dataset.submitting;
    setFormBusy(searchForm, false);
  }
});

document.getElementById('print-search-results').addEventListener('click', () => printView('search', 'search-results'));

function printView(target, source) {
  document.body.dataset.printTarget = target;
  document.body.dataset.printSource = source;
  window.print();
}

function variantOutputMarkup(variant, lifecycle = false, history = false) {
  const questions = variant.student_questions || [];
  const mcqCount = questions.filter((question) => question.question_type === 'MULTIPLE_CHOICE').length;
  const essayCount = questions.filter((question) => question.question_type === 'ESSAY').length;
  const questionsByNumber = new Map(questions.map((question) => [question.number, question]));
  const answers = variant.answer_key || [];
  const mcqAnswers = answers.filter((item) => questionsByNumber.get(item.number)?.question_type === 'MULTIPLE_CHOICE');
  const essayAnswers = answers.filter((item) => questionsByNumber.get(item.number)?.question_type === 'ESSAY');
  const examDate = variant.exam_date
    ? new Date(`${variant.exam_date}T00:00:00`).toLocaleDateString('vi-VN')
    : 'Chưa chọn ngày';
  const statusLabel = historyStatusLabel(variant.status);
  return `
    ${history ? `
      <div class="history-detail-top">
        <div>
          <p class="eyebrow">${escapeHtml(variant.subject)}${variant.subject_code ? ` · ${escapeHtml(variant.subject_code)}` : ''}</p>
          <h2>Đề mã ${escapeHtml(variant.code)}</h2>
          <p>${escapeHtml(variant.session_name || 'Chưa gắn đợt thi')} · Năm học ${escapeHtml(variant.academic_year)}</p>
        </div>
        <span class="history-status-badge">${escapeHtml(statusLabel)}</span>
      </div>
      <div class="history-detail-meta">
        <div><span>NGÀY THI</span><strong>${escapeHtml(examDate)}${variant.shift_label ? ` · ${escapeHtml(variant.shift_label)}` : ''}</strong></div>
        <div><span>THỜI LƯỢNG</span><strong>${escapeHtml(variant.duration_minutes || '—')} phút</strong></div>
        <div><span>CẤU TRÚC</span><strong>${mcqCount ? `${mcqCount} TN` : ''}${mcqCount && essayCount ? ' · ' : ''}${essayCount ? `${essayCount} TL` : ''}</strong></div>
      </div>` : ''}
    <div class="exam-paper" data-print-section="paper">
      <div class="exam-paper-heading">
        <strong>ĐỀ THI ${escapeHtml(variant.subject)}</strong>
        <span>Năm học ${escapeHtml(variant.academic_year)} · Mã đề ${escapeHtml(variant.code)}</span>
        ${variant.session_name ? `<span>Đợt: ${escapeHtml(variant.session_name)}</span>` : ''}
        ${variant.exam_date ? `<span>Ngày thi: ${escapeHtml(variant.exam_date)}${variant.shift_label ? ` · ${escapeHtml(variant.shift_label)}` : ''}</span>` : ''}
        ${variant.created_at ? `<span>Đã tạo: ${escapeHtml(new Date(variant.created_at).toLocaleString('vi-VN'))}</span>` : ''}
        <span>Thời gian: ${escapeHtml(variant.duration_minutes)} phút · Tổng điểm: ${escapeHtml(variant.total_points)}</span>
        <span>${mcqCount ? `${mcqCount} câu trắc nghiệm` : ''}${mcqCount && essayCount ? ' · ' : ''}${essayCount ? `${essayCount} câu tự luận` : ''}</span>
      </div>
      ${history ? '<div class="history-question-list" aria-label="Danh sách câu hỏi trong đề">' : ''}
      ${questions.map((question) => `
        <article class="exam-question">
          <strong>Câu ${question.number}.</strong> ${escapeHtml(question.content)}
          ${(question.options || []).map((option) => `
            <div class="exam-option">${escapeHtml(option.label)}. ${escapeHtml(option.content)}</div>
          `).join('')}
        </article>
      `).join('')}
      ${history ? '</div>' : ''}
    </div>
    <section class="exam-answer-key hidden" data-print-section="answers">
      <div class="exam-paper-heading">
        <strong>ĐÁP ÁN MÃ ĐỀ ${escapeHtml(variant.code)}</strong>
        <span>${escapeHtml(variant.subject)}${variant.subject_code ? ` (${escapeHtml(variant.subject_code)})` : ''} · Năm học ${escapeHtml(variant.academic_year)}</span>
        ${variant.session_name ? `<span>Đợt: ${escapeHtml(variant.session_name)}${variant.session_starts_on ? ` · bắt đầu ${escapeHtml(variant.session_starts_on)}` : ''}</span>` : ''}
        ${variant.exam_date ? `<span>Ngày thi: ${escapeHtml(variant.exam_date)}${variant.shift_label ? ` · ${escapeHtml(variant.shift_label)}` : ''}</span>` : ''}
      </div>
      ${mcqAnswers.length ? `
        <h3>Trắc nghiệm</h3>
        <div class="answer-grid">${mcqAnswers.map((item) => `
          <div class="answer-cell"><strong>${item.number}.</strong> ${escapeHtml(item.answer || '')}</div>
        `).join('')}</div>` : ''}
      ${essayAnswers.length ? `
        <h3>Đáp án / gợi ý tự luận</h3>
        ${essayAnswers.map((item) => `
          <article class="essay-answer-item"><strong>Câu ${item.number}.</strong><div>${escapeHtml(item.answer || 'Chưa có đáp án tham khảo.')}</div></article>
        `).join('')}` : ''}
      ${!answers.length ? '<p>Không có dữ liệu đáp án trong bản lưu này.</p>' : ''}
    </section>
    <div class="exam-output-actions no-print">
      <button class="secondary is-active" type="button" data-view="paper" aria-pressed="true">Nội dung đề</button>
      <button class="secondary" type="button" data-view="answers" aria-pressed="false">Đáp án</button>
      <button class="secondary" type="button" data-print="paper">In đề / Lưu PDF</button>
      <button class="secondary" type="button" data-print="answers">In đáp án / Lưu PDF</button>
    </div>
    <p class="variant-management-summary no-print">Trạng thái: ${escapeHtml(statusLabel)}${variant.released_by ? ` · Phát hành bởi ${escapeHtml(variant.released_by)}` : ''}${variant.released_at ? ` · ${escapeHtml(new Date(variant.released_at).toLocaleString('vi-VN'))}` : ''}</p>
    ${lifecycle ? `
      <div class="exam-lifecycle no-print">
        <p id="variant-status">Trạng thái: ${escapeHtml(variant.status || 'DRAFT')}</p>
        <label>Người phát hành
          <input id="exam-released-by" maxlength="120" autocomplete="name" placeholder="Tên người phát hành">
        </label>
        <button class="primary" type="button" id="release-exam-variant" data-variant-id="${escapeHtml(variant.variant_id)}">Phát hành</button>
        <button class="secondary" type="button" id="discard-exam-variant" data-variant-id="${escapeHtml(variant.variant_id)}">Hủy bản nháp</button>
      </div>` : ''}
  `;
}

function connectPrintButtons(container) {
  container.querySelectorAll('[data-print]').forEach((button) => {
    button.addEventListener('click', () => printView(button.dataset.print, container.id));
  });
  container.querySelectorAll('[data-view]').forEach((button) => {
    button.addEventListener('click', () => {
      const showAnswers = button.dataset.view === 'answers';
      container.querySelector('[data-print-section="paper"]')?.classList.toggle('hidden', showAnswers);
      container.querySelector('[data-print-section="answers"]')?.classList.toggle('hidden', !showAnswers);
      container.querySelectorAll('[data-view]').forEach((viewButton) => {
        const active = viewButton === button;
        viewButton.classList.toggle('is-active', active);
        viewButton.setAttribute('aria-pressed', String(active));
      });
    });
  });
}

let examHistoryBatches = [];
let selectedHistoryVariantId = null;
let examHistoryFiltersInitialized = false;

function historyStatusLabel(status) {
  return ({ RELEASED: 'Đã phát hành', DRAFT: 'Bản nháp', DISCARDED: 'Đã hủy' })[status] || status || 'Không rõ';
}

function setHistoryFilterOptions(select, values, allLabel) {
  const previous = select.value;
  select.innerHTML = `<option value="">${escapeHtml(allLabel)}</option>${values.map((value) =>
    `<option value="${escapeHtml(value.value)}">${escapeHtml(value.label)}</option>`
  ).join('')}`;
  if (values.some((value) => value.value === previous)) select.value = previous;
}

function updateExamHistoryFilters() {
  const subjects = new Map();
  const years = new Set();
  const sessions = new Map();
  examHistoryBatches.forEach((batch) => {
    subjects.set(batch.subject, batch.subject_name || batch.subject);
    years.add(batch.academic_year);
    const key = `${batch.subject}|${batch.academic_year}|${batch.session_id || batch.session_name || '__none__'}`;
    sessions.set(key, {
      value: key,
      label: `${batch.subject_name || batch.subject} · ${batch.academic_year} · ${batch.session_name || 'Chưa gắn đợt thi'}`,
    });
  });
  setHistoryFilterOptions(document.getElementById('history-subject-filter'),
    [...subjects].map(([value, label]) => ({ value, label })), 'Tất cả môn');
  setHistoryFilterOptions(document.getElementById('history-year-filter'),
    [...years].sort((a, b) => String(b).localeCompare(String(a))).map((value) => ({ value, label: value })), 'Tất cả năm');
  setHistoryFilterOptions(document.getElementById('history-session-filter'), [...sessions.values()], 'Tất cả đợt');
  if (!examHistoryFiltersInitialized && subjects.size) {
    document.getElementById('history-subject-filter').value = subjects.keys().next().value;
    examHistoryFiltersInitialized = true;
  }
}

function renderExamHistory() {
  const host = document.getElementById('exam-history-tree');
  const subjectFilter = document.getElementById('history-subject-filter').value;
  const yearFilter = document.getElementById('history-year-filter').value;
  const sessionFilter = document.getElementById('history-session-filter').value;
  const query = document.getElementById('history-search-filter').value.trim().toLocaleLowerCase('vi');
  const filtered = examHistoryBatches.map((batch) => ({
    ...batch,
    variants: batch.variants.filter((variant) => {
      const haystack = [variant.code, variant.status, batch.shift_label, batch.session_name,
        batch.academic_year, batch.exam_date, batch.subject_name, batch.subject].filter(Boolean).join(' ').toLocaleLowerCase('vi');
      return !query || haystack.includes(query);
    }),
  })).filter((batch) => {
    const key = `${batch.subject}|${batch.academic_year}|${batch.session_id || batch.session_name || '__none__'}`;
    return (!subjectFilter || batch.subject === subjectFilter)
      && (!yearFilter || batch.academic_year === yearFilter)
      && (!sessionFilter || key === sessionFilter)
      && (batch.variants.length || (!query && !batch.variants.length));
  });
  const variantCount = filtered.reduce((total, batch) => total + batch.variants.length, 0);
  document.getElementById('history-result-count').textContent = `${variantCount} mã đề · ${filtered.length} lần tạo`;
  document.getElementById('exam-history-summary').innerHTML = filtered.length
    ? `<strong>${variantCount}</strong> mã đề được tìm thấy <span>· Năm học được đặt trước đợt thi để phân biệt các kỳ lặp lại.</span>`
    : 'Không tìm thấy mã đề phù hợp với bộ lọc.';
  if (!filtered.length) {
    host.innerHTML = `<div class="empty">${examHistoryBatches.length ? 'Thử đổi bộ lọc hoặc từ khóa tìm kiếm.' : 'Chưa có mã đề nào được lưu.'}</div>`;
    return;
  }

  const subjects = new Map();
  filtered.forEach((batch) => {
    if (!subjects.has(batch.subject)) subjects.set(batch.subject, { name: batch.subject_name, batches: [] });
    subjects.get(batch.subject).batches.push(batch);
  });
  host.innerHTML = [...subjects.entries()].map(([subjectCode, subject]) => {
    const years = new Map();
    subject.batches.forEach((batch) => {
      if (!years.has(batch.academic_year)) years.set(batch.academic_year, []);
      years.get(batch.academic_year).push(batch);
    });
    return `<details class="history-subject" open>
      <summary>${escapeHtml(subject.name)} <span>${escapeHtml(subjectCode)}</span></summary>
      ${[...years.entries()].sort(([a], [b]) => String(b).localeCompare(String(a))).map(([year, yearBatches]) => {
        const sessions = new Map();
        yearBatches.forEach((batch) => {
          const sessionKey = `${batch.session_id || batch.session_name || '__none__'}|${batch.exam_date || ''}`;
          if (!sessions.has(sessionKey)) sessions.set(sessionKey, { name: batch.session_name || 'Chưa gắn đợt thi', date: batch.exam_date, batches: [] });
          sessions.get(sessionKey).batches.push(batch);
        });
        return `<details class="history-year" open>
          <summary><span class="history-node-icon">▦</span>Năm học ${escapeHtml(year)} <span>${yearBatches.reduce((sum, item) => sum + item.variants.length, 0)} mã</span></summary>
          ${[...sessions.values()].map((session) => `
            <details class="history-session" open>
              <summary><span class="history-node-icon">◷</span>${escapeHtml(session.name)} <span>${session.date ? escapeHtml(new Date(`${session.date}T00:00:00`).toLocaleDateString('vi-VN')) : 'Chưa có ngày thi'}</span></summary>
              ${session.batches.map((batch) => `
                <div class="history-batch">
                  <div class="history-batch-heading"><strong>Lần tạo</strong><span>${escapeHtml(new Date(batch.created_at).toLocaleString('vi-VN'))}${batch.shift_label ? ` · ${escapeHtml(batch.shift_label)}` : ''}</span></div>
                  ${batch.variants.length ? `<div class="history-code-list">${batch.variants.map((variant) => `
                    <button class="history-variant${Number(variant.variant_id) === Number(selectedHistoryVariantId) ? ' is-selected' : ''}" type="button" data-variant-id="${variant.variant_id}" aria-pressed="${Number(variant.variant_id) === Number(selectedHistoryVariantId)}">
                      <strong>${escapeHtml(variant.code)}</strong><span>${variant.question_count} câu · ${escapeHtml(historyStatusLabel(variant.status))}</span>
                    </button>
                  `).join('')}</div>` : '<p class="muted">Lần tạo này chưa sinh được mã đề.</p>'}
                </div>
              `).join('')}
            </details>`).join('')}
        </details>`;
      }).join('')}
    </details>`;
  }).join('');
}

async function refreshExamHistory() {
  const host = document.getElementById('exam-history-tree');
  host.innerHTML = '<div class="empty">Đang tải lịch sử mã đề…</div>';
  try {
    examHistoryBatches = await apiRequest('/exams/history');
    updateExamHistoryFilters();
    const variants = examHistoryBatches.flatMap((batch) => batch.variants || []);
    const selected = variants.find((variant) => Number(variant.variant_id) === Number(selectedHistoryVariantId)) || variants[0];
    if (selected) {
      selectedHistoryVariantId = Number(selected.variant_id);
      renderExamHistory();
      await showExamHistoryVariant(selected.variant_id, false);
    } else {
      selectedHistoryVariantId = null;
      document.getElementById('exam-history-detail').classList.add('hidden');
      document.querySelector('.history-layout').classList.remove('has-detail');
      renderExamHistory();
    }
  } catch (error) {
    host.innerHTML = `<div class="empty">${escapeHtml(error.message)}</div>`;
  }
}

async function showExamHistoryVariant(variantId, scrollToDetail = true) {
  selectedHistoryVariantId = Number(variantId);
  renderExamHistory();
  const detail = document.getElementById('exam-history-detail');
  document.querySelector('.history-layout').classList.add('has-detail');
  detail.classList.remove('hidden');
  detail.innerHTML = '<div class="empty">Đang tải mã đề…</div>';
  try {
    const variant = await apiRequest(`/exams/variants/${encodeURIComponent(variantId)}?include_answer_key=true`);
    detail.innerHTML = variantOutputMarkup(variant, false, true);
    connectPrintButtons(detail);
    if (scrollToDetail) detail.scrollIntoView({ behavior: 'smooth', block: 'start' });
  } catch (error) {
    detail.innerHTML = `<div class="empty">${escapeHtml(error.message)}</div>`;
  }
}

document.getElementById('refresh-exam-history').addEventListener('click', refreshExamHistory);
['history-subject-filter', 'history-year-filter', 'history-session-filter'].forEach((id) => {
  document.getElementById(id).addEventListener('change', renderExamHistory);
});
document.getElementById('history-search-filter').addEventListener('input', renderExamHistory);
document.getElementById('exam-history-tree').addEventListener('click', (event) => {
  const button = event.target.closest('[data-variant-id]');
  if (button) showExamHistoryVariant(button.dataset.variantId);
});

window.addEventListener('afterprint', () => {
  delete document.body.dataset.printTarget;
  delete document.body.dataset.printSource;
});

document.getElementById('refresh-bank')
  .addEventListener('click', refreshQuestionBank);

// Chuyển mục điều hướng giữa các panel.
document.body.dataset.activePanel = document.querySelector('.panel.active')?.id || 'add-panel';
document.querySelectorAll('.tab').forEach((button) => {
  button.addEventListener('click', () => {
    document.querySelectorAll('.tab, .panel').forEach((element) => {
      element.classList.remove('active');
    });

    button.classList.add('active');
    document.getElementById(button.dataset.panel).classList.add('active');
    document.body.dataset.activePanel = button.dataset.panel;

    if (button.dataset.panel === 'bank-panel') refreshQuestionBank();
    if (button.dataset.panel === 'exam-history-panel') refreshExamHistory();
  });
});

/* Sinh đề */

function examNumber(id) {
  return Number(document.getElementById(id).value);
}

function updateExamMatrixStatus(countId, bloomIds, difficultyIds, statusId) {
  const bloomTotal = bloomIds.reduce((total, id) => total + examNumber(id), 0);
  const difficultyTotal = difficultyIds.reduce((total, id) => total + examNumber(id), 0);
  const expected = examNumber(countId);
  const status = document.getElementById(statusId);
  const valid = bloomTotal === expected && difficultyTotal === expected;

  const describe = (name, total) => total === expected
    ? `${name} ${total}/${expected}`
    : `${name} ${total}/${expected} (${total < expected ? `thiếu ${expected - total}` : `thừa ${total - expected}`})`;

  status.textContent = `${describe('Bloom', bloomTotal)} · ${describe('Độ khó', difficultyTotal)}`;
  status.classList.toggle('is-valid', valid);
  status.classList.toggle('is-invalid', !valid);
}

function selectedExamType(type) {
  const mode = document.getElementById('exam-question-mode').value;
  return mode === 'both' || mode === type;
}

function updateExamQuestionMode() {
  const mcq = selectedExamType('mcq');
  const essay = selectedExamType('essay');
  document.getElementById('exam-mcq-count-wrap').classList.toggle('hidden', !mcq);
  document.getElementById('exam-mcq-matrix-section').classList.toggle('hidden', !mcq);
  document.getElementById('exam-essay-count-wrap').classList.toggle('hidden', !essay);
  document.getElementById('exam-essay-matrix-section').classList.toggle('hidden', !essay);
  document.getElementById('exam-overlap-wrap').classList.toggle('hidden', !mcq);
  document.querySelectorAll('#exam-chapter-quotas input[data-question-type]').forEach((input) => {
    input.classList.toggle('hidden', input.dataset.questionType === 'MULTIPLE_CHOICE' ? !mcq : !essay);
  });
  updateExamMatrixStatus('exam-mcq-count',
    ['exam-mcq-remember', 'exam-mcq-understand', 'exam-mcq-apply', 'exam-mcq-apply-high'],
    ['exam-mcq-easy', 'exam-mcq-medium', 'exam-mcq-hard'], 'exam-mcq-matrix-status');
  updateExamMatrixStatus('exam-essay-count',
    ['exam-essay-understand', 'exam-essay-apply', 'exam-essay-apply-high'],
    ['exam-essay-easy', 'exam-essay-medium', 'exam-essay-hard'], 'exam-essay-matrix-status');
}

document.getElementById('exam-question-mode').addEventListener('change', () => {
  proposedExamMatrix = null;
  proposedExamSignature = null;
  document.getElementById('exam-proposed-matrix').replaceChildren();
  document.getElementById('exam-proposed-matrix').classList.add('hidden');
  updateExamQuestionMode();
  updateExamOverlapPolicy();
});

function updateExamMatrixStatuses() {
  updateExamMatrixStatus('exam-mcq-count',
    ['exam-mcq-remember', 'exam-mcq-understand', 'exam-mcq-apply', 'exam-mcq-apply-high'],
    ['exam-mcq-easy', 'exam-mcq-medium', 'exam-mcq-hard'],
    'exam-mcq-matrix-status');
  updateExamMatrixStatus('exam-essay-count',
    ['exam-essay-understand', 'exam-essay-apply', 'exam-essay-apply-high'],
    ['exam-essay-easy', 'exam-essay-medium', 'exam-essay-hard'],
    'exam-essay-matrix-status');
}

let examPolicyTimer = null;
async function updateExamOverlapPolicy() {
  const payload = buildExamPayload();
  const total = payload.mcq_count + payload.essay_count;
  if (!Number.isFinite(total) || total < 1) return;
  try {
    const policy = await apiRequest(`/exams/policy?total=${encodeURIComponent(total)}`);
    const overlap = document.getElementById('exam-overlap');
    overlap.max = String(policy.max_shared_total);
    if (examNumber('exam-overlap') > policy.max_shared_total) {
      overlap.value = String(policy.max_shared_total);
    }
    const overlapK = examNumber('exam-overlap');
    const hardCooldown = policy.hard_cooldown_sessions === null
      ? 'Câu khó chỉ được dùng lại sau khi làm mới kho.'
      : policy.hard_cooldown_sessions === 0
        ? 'Câu khó được dùng lại ở đợt sau.'
        : `Câu khó được dùng lại sau ${policy.hard_cooldown_sessions} đợt đã phát hành.`;
    document.getElementById('exam-overlap-policy').textContent =
      `Tổng trùng tối đa ${policy.max_shared_total} câu để đề khác nhau hơn ${Math.round(policy.min_difference_ratio * 100)}%. ` +
      `Cùng ca: dễ ≤ ${overlapK}, vừa ≤ ${Math.floor(overlapK / 2)}, khó = 0. ${hardCooldown}`;
  } catch {
    // The API remains the source of truth when the batch is submitted.
  }
}

document.querySelectorAll('#exam-panel input[type="number"]')
  .forEach((input) => input.addEventListener('input', () => {
    updateExamMatrixStatuses();
    window.clearTimeout(examPolicyTimer);
    examPolicyTimer = window.setTimeout(updateExamOverlapPolicy, 250);
  }));
updateExamMatrixStatuses();
updateExamQuestionMode();
updateExamOverlapPolicy();

async function renderExamChapterQuotas() {
  const wrapper = document.getElementById('exam-chapter-quotas');
  if (document.getElementById('exam-collapse-chapters').checked) {
    wrapper.classList.add('hidden');
    wrapper.replaceChildren();
    return;
  }
  const subject = document.getElementById('exam-subject').value;
  if (!subject) return;
  const metadata = await apiRequest(`/metadata?subject=${encodeURIComponent(subject)}`);
  wrapper.classList.remove('hidden');
  wrapper.innerHTML = `
    <p class="exam-help">Nhập tổng câu trắc nghiệm và tự luận cho từng chương. Hai tổng phải khớp số câu phía trên.</p>
    <div class="exam-chapter-header"><strong>Chương</strong><strong>Trắc nghiệm</strong><strong>Tự luận</strong></div>
    ${(metadata.chapters || []).map((chapter, index) => `
      <div class="exam-chapter-row">
        <span>${escapeHtml(chapter)}</span>
        <input aria-label="Số câu trắc nghiệm ${escapeHtml(chapter)}" type="number" min="0" value="0" data-chapter-index="${index}" data-question-type="MULTIPLE_CHOICE">
        <input aria-label="Số câu tự luận ${escapeHtml(chapter)}" type="number" min="0" value="0" data-chapter-index="${index}" data-question-type="ESSAY">
        <span class="exam-chapter-name hidden">${escapeHtml(chapter)}</span>
      </div>`).join('')}
    <input class="hidden" type="hidden" value="${escapeHtml(JSON.stringify(metadata.chapters || []))}" id="exam-chapter-values">`;
  updateExamQuestionMode();
}

document.getElementById('exam-subject').addEventListener('change', () => {
  proposedExamMatrix = null;
  proposedExamSignature = null;
  document.getElementById('exam-proposed-matrix').replaceChildren();
  document.getElementById('exam-proposed-matrix').classList.add('hidden');
  renderExamChapterQuotas().catch((error) => setMessage(document.getElementById('exam-message'), error.message, true));
  renderExamSessions().catch((error) => setMessage(document.getElementById('exam-message'), error.message, true));
  renderHardUnlockHistory().catch(() => {});
});
document.getElementById('exam-collapse-chapters').addEventListener('change', () => {
  renderExamChapterQuotas().catch((error) => setMessage(document.getElementById('exam-message'), error.message, true));
});

async function renderExamSessions() {
  const subject = document.getElementById('exam-subject').value;
  const select = document.getElementById('exam-session-select');
  const priorValue = select.value;
  let sessions = [];
  if (subject) {
    sessions = await apiRequest(`/exams/sessions?subject=${encodeURIComponent(subject)}`);
  }
  select.innerHTML = `<option value="">Không liên kết đợt</option>
    ${sessions.map((session) => `<option value="${escapeHtml(session.id)}">${escapeHtml(session.name)} · ${escapeHtml(session.academic_year)} · ${escapeHtml(session.starts_on)}</option>`).join('')}
    <option value="__new__">Tạo đợt thi mới…</option>`;
  if ([...select.options].some((option) => option.value === priorValue)) select.value = priorValue;
  const isNew = select.value === '__new__';
  document.getElementById('exam-session-name-wrap').classList.toggle('hidden', !isNew);
  document.getElementById('exam-session-start-wrap').classList.toggle('hidden', !isNew);
}

document.getElementById('exam-session-select').addEventListener('change', (event) => {
  const isNew = event.currentTarget.value === '__new__';
  document.getElementById('exam-session-name-wrap').classList.toggle('hidden', !isNew);
  document.getElementById('exam-session-start-wrap').classList.toggle('hidden', !isNew);
});

async function renderHardUnlockHistory() {
  const subject = document.getElementById('exam-subject').value;
  const host = document.getElementById('exam-hard-unlock-history');
  if (!subject) { host.replaceChildren(); return; }
  const history = await apiRequest(`/exams/subjects/${encodeURIComponent(subject)}/hard-unlocks`);
  host.innerHTML = history.length ? history.map((item) => `
    <li>${escapeHtml(item.created_at)} · ${escapeHtml(item.performed_by)} — ${escapeHtml(item.reason)}</li>
  `).join('') : '<li>Chưa có lần mở khóa nào.</li>';
}

document.getElementById('unlock-hard-bank').addEventListener('click', async (event) => {
  const button = event.currentTarget;
  const subject = document.getElementById('exam-subject').value;
  const confirmSubject = document.getElementById('exam-unlock-confirm').value.trim();
  const reason = document.getElementById('exam-unlock-reason').value.trim();
  const performedBy = document.getElementById('exam-unlock-by').value.trim();
  if (!subject) { setMessage(document.getElementById('exam-message'), 'Chọn môn học trước.', true); return; }
  if (confirmSubject !== subject) { setMessage(document.getElementById('exam-message'), 'Mã môn xác nhận chưa khớp.', true); return; }
  if (reason.length < 10 || performedBy.length < 2) {
    setMessage(document.getElementById('exam-message'), 'Nhập lý do từ 10 ký tự và tên người thực hiện.', true);
    return;
  }
  button.disabled = true;
  try {
    await apiRequest(`/exams/subjects/${encodeURIComponent(subject)}/hard-unlock`, {
      method: 'POST',
      body: JSON.stringify({ confirm_subject: confirmSubject, reason, performed_by: performedBy }),
    });
    document.getElementById('exam-unlock-confirm').value = '';
    document.getElementById('exam-unlock-reason').value = '';
    await renderHardUnlockHistory();
    setMessage(document.getElementById('exam-message'), 'Đã mở khóa kho câu khó và ghi lịch sử.');
  } catch (error) {
    setMessage(document.getElementById('exam-message'), error.message, true);
  } finally {
    button.disabled = false;
  }
});

function chapterQuotasFor(questionType, total) {
  if (document.getElementById('exam-collapse-chapters').checked) return { '*': total };
  const chapters = JSON.parse(document.getElementById('exam-chapter-values')?.value || '[]');
  const quotas = {};
  document.querySelectorAll(`#exam-chapter-quotas input[data-question-type="${questionType}"]`)
    .forEach((input) => {
      const chapter = chapters[Number(input.dataset.chapterIndex)];
      if (chapter) quotas[chapter] = Number(input.value || 0);
    });
  const sum = Object.values(quotas).reduce((left, right) => left + right, 0);
  if (sum !== total) {
    throw new Error(`Tổng phân bổ chương ${questionType === 'MULTIPLE_CHOICE' ? 'trắc nghiệm' : 'tự luận'} phải bằng ${total} (hiện là ${sum}).`);
  }
  return quotas;
}

async function requestExamMatrix(questionType, total, chapters, bloom, difficulty, overlap) {
  if (!total) return { feasible: true, cells: [] };
  const result = await apiRequest('/exams/matrix/propose', {
    method: 'POST',
    body: JSON.stringify({
      subject: document.getElementById('exam-subject').value,
      question_type: questionType,
      exclude_templates: document.getElementById('exclude-templates').checked,
      total,
      exam_total: (() => {
        const payload = buildExamPayload();
        return payload.mcq_count + payload.essay_count;
      })(),
      chapters,
      bloom,
      difficulty,
      planned_variants: examNumber('exam-planned-variants'),
      overlap_limit: overlap,
      locks: proposedExamSignature === currentExamProposalSignature(buildExamPayload())
        ? collectLockedCells(questionType)
        : [],
    }),
  });
  if (!result.feasible) {
    const first = result.shortages?.[0];
    if (first?.cell) {
      throw new Error(`Thiếu câu ở ${first.cell.chapter} – ${first.cell.bloom} – ${first.cell.difficulty}: cần ${first.needed}, có ${first.available}.`);
    }
    if (first?.dimension) {
      throw new Error(`Thiếu theo ${first.dimension} ${first.key}: cần ${first.needed}, có ${first.available}.`);
    }
    throw new Error('Không thể phân bổ ma trận theo các giới hạn hiện tại.');
  }
  return result;
}

function currentExamProposalSignature(payload = buildExamPayload()) {
  return JSON.stringify({
    subject: payload.subject,
    mcq_count: payload.mcq_count,
    essay_count: payload.essay_count,
    mcq_bloom: payload.mcq_bloom,
    mcq_difficulty: payload.mcq_difficulty,
    essay_bloom: payload.essay_bloom,
    essay_difficulty: payload.essay_difficulty,
    overlap_limit_mcq: payload.overlap_limit_mcq,
    planned_variants: examNumber('exam-planned-variants'),
    mcq_chapters: payload.mcq_count
      ? chapterQuotasFor('MULTIPLE_CHOICE', payload.mcq_count)
      : {},
    essay_chapters: payload.essay_count
      ? chapterQuotasFor('ESSAY', payload.essay_count)
      : {},
  });
}

function renderExamMatrixProposals(proposals) {
  const host = document.getElementById('exam-proposed-matrix');
  const blocks = [
    ...(selectedExamType('mcq') ? [['Trắc nghiệm', proposals.mcq]] : []),
    ...(selectedExamType('essay') ? [['Tự luận', proposals.essay]] : []),
  ];
  host.innerHTML = blocks.map(([title, result]) => `
    <h4>${title}</h4>
    ${result.cells.length ? `<div class="exam-proposed-table">
      <div class="exam-proposed-head"><span>Chương</span><span>Bloom</span><span>Độ khó</span><span>Câu / kho · số mã ước tính</span></div>
      ${result.cells.map((cell) => `<div class="exam-proposed-row">
        <span>${escapeHtml(cell.chapter)}</span><span>${escapeHtml(LABELS.bloom[cell.bloom] || cell.bloom)}</span>
        <span>${escapeHtml(LABELS.difficulty[cell.difficulty] || cell.difficulty)}</span>
        <label class="exam-cell-count"><input type="number" min="0" max="${cell.capacity}" value="${cell.count}"
          data-question-type="${title === 'Trắc nghiệm' ? 'MULTIPLE_CHOICE' : 'ESSAY'}"
          data-chapter="${escapeHtml(cell.chapter)}" data-bloom="${escapeHtml(cell.bloom)}"
          data-difficulty="${escapeHtml(cell.difficulty)}" data-original="${cell.count}" data-locked="false">
          <span>/ ${cell.capacity} · ${cell.count ? `~${cell.max_variants_estimate} mã` : '—'}</span></label>
      </div>`).join('')}
    </div>${result.excluded_unclassified ? `<p class="exam-help">Đã loại ${result.excluded_unclassified} câu chưa đủ metadata để xếp vào ma trận.</p>` : ''}` : '<p class="exam-help">Không có câu ở dạng này.</p>'}`).join('');
  host.classList.remove('hidden');
  host.querySelectorAll('.exam-cell-count input').forEach((input) => {
    input.addEventListener('input', () => {
      input.dataset.locked = String(Number(input.value) !== Number(input.dataset.original));
      input.closest('.exam-proposed-row').classList.toggle('is-locked', input.dataset.locked === 'true');
    });
  });
}

function collectLockedCells(questionType) {
  return [...document.querySelectorAll('.exam-cell-count input')]
    .filter((input) => input.dataset.questionType === questionType && input.dataset.locked === 'true')
    .map((input) => ({
      chapter: input.dataset.chapter,
      bloom: input.dataset.bloom,
      difficulty: input.dataset.difficulty,
      count: Number(input.value || 0),
    }));
}

function collectProposedCells(questionType, expectedTotal, chapterQuota, bloomQuota, difficultyQuota) {
  const cells = [...document.querySelectorAll('.exam-cell-count input')]
    .filter((input) => input.dataset.questionType === questionType)
    .map((input) => ({
      chapter: input.dataset.chapter,
      bloom: input.dataset.bloom,
      difficulty: input.dataset.difficulty,
      count: Number(input.value || 0),
    }));
  if (cells.reduce((sum, cell) => sum + cell.count, 0) !== expectedTotal) {
    throw new Error(`Tổng ma trận phải bằng ${expectedTotal} câu.`);
  }
  for (const [dimension, requested] of Object.entries({
    chapter: chapterQuota,
    bloom: bloomQuota,
    difficulty: difficultyQuota,
  })) {
    const actual = {};
    cells.forEach((cell) => { actual[cell[dimension]] = (actual[cell[dimension]] || 0) + cell.count; });
    const positive = (values) => Object.entries(values).filter(([, count]) => count > 0).sort();
    if (JSON.stringify(positive(actual)) !== JSON.stringify(positive(requested))) {
      throw new Error(`Ma trận đã chỉnh phải giữ nguyên phân bổ theo ${dimension}.`);
    }
  }
  return cells;
}

async function proposeCurrentExamMatrix() {
  const payload = buildExamPayload();
  const signature = currentExamProposalSignature(payload);
  const mcqChapters = payload.mcq_count
    ? chapterQuotasFor('MULTIPLE_CHOICE', payload.mcq_count)
    : {};
  const essayChapters = payload.essay_count
    ? chapterQuotasFor('ESSAY', payload.essay_count)
    : {};
  const mcq = await requestExamMatrix(
    'MULTIPLE_CHOICE', payload.mcq_count, mcqChapters,
    payload.mcq_bloom, payload.mcq_difficulty, payload.overlap_limit_mcq,
  );
  const essay = await requestExamMatrix(
    'ESSAY', payload.essay_count, essayChapters,
    payload.essay_bloom, payload.essay_difficulty, payload.overlap_limit_mcq,
  );
  proposedExamMatrix = { mcq, essay };
  proposedExamSignature = signature;
  renderExamMatrixProposals(proposedExamMatrix);
  return proposedExamMatrix;
}

document.getElementById('propose-exam-matrix').addEventListener('click', async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    await proposeCurrentExamMatrix();
    setMessage(document.getElementById('exam-message'), 'Đã phân bổ xong. Kiểm tra ma trận và kho trước khi tạo đợt.');
  } catch (error) {
    setMessage(document.getElementById('exam-message'), error.message, true);
  } finally {
    button.disabled = false;
  }
});

function buildExamPayload() {
  const mcqSelected = selectedExamType('mcq');
  const essaySelected = selectedExamType('essay');
  return {
    subject: document.getElementById('exam-subject').value,
    academic_year: document.getElementById('exam-year').value.trim(),
    mcq_count: mcqSelected ? examNumber('exam-mcq-count') : 0,
    mcq_bloom: {
      REMEMBER: mcqSelected ? examNumber('exam-mcq-remember') : 0,
      UNDERSTAND: mcqSelected ? examNumber('exam-mcq-understand') : 0,
      APPLY: mcqSelected ? examNumber('exam-mcq-apply') : 0,
      APPLY_HIGH: mcqSelected ? examNumber('exam-mcq-apply-high') : 0,
    },
    mcq_difficulty: {
      EASY: mcqSelected ? examNumber('exam-mcq-easy') : 0,
      MEDIUM: mcqSelected ? examNumber('exam-mcq-medium') : 0,
      HARD: mcqSelected ? examNumber('exam-mcq-hard') : 0,
    },
    essay_count: essaySelected ? examNumber('exam-essay-count') : 0,
    essay_bloom: {
      UNDERSTAND: essaySelected ? examNumber('exam-essay-understand') : 0,
      APPLY: essaySelected ? examNumber('exam-essay-apply') : 0,
      APPLY_HIGH: essaySelected ? examNumber('exam-essay-apply-high') : 0,
    },
    essay_difficulty: {
      EASY: essaySelected ? examNumber('exam-essay-easy') : 0,
      MEDIUM: essaySelected ? examNumber('exam-essay-medium') : 0,
      HARD: essaySelected ? examNumber('exam-essay-hard') : 0,
    },
    overlap_limit_mcq: selectedExamType('mcq') ? examNumber('exam-overlap') : 0,
    duration_minutes: examNumber('exam-duration'),
    total_points: examNumber('exam-points'),
  };
}

document.getElementById('create-exam-batch').addEventListener('click', async () => {
  const button = document.getElementById('create-exam-batch');
  const message = document.getElementById('exam-message');
  button.disabled = true;
  activeExamBatchId = null;
  document.getElementById('generate-exam-variant').disabled = true;

  try {
    const payload = buildExamPayload();
    const mcqBloomTotal = Object.values(payload.mcq_bloom).reduce((a, b) => a + b, 0);
    const mcqDifficultyTotal =
      Object.values(payload.mcq_difficulty).reduce((a, b) => a + b, 0);
    const essayBloomTotal = Object.values(payload.essay_bloom).reduce((a, b) => a + b, 0);
    const essayDifficultyTotal =
      Object.values(payload.essay_difficulty).reduce((a, b) => a + b, 0);

    if (!payload.subject) throw new Error('Chọn môn học trước.');
    if (mcqBloomTotal !== payload.mcq_count) {
      throw new Error('Tổng Bloom trắc nghiệm phải bằng số câu trắc nghiệm.');
    }
    if (mcqDifficultyTotal !== payload.mcq_count) {
      throw new Error('Tổng độ khó trắc nghiệm phải bằng số câu trắc nghiệm.');
    }
    if (essayBloomTotal !== payload.essay_count) {
      throw new Error('Tổng Bloom tự luận phải bằng số câu tự luận.');
    }
    if (essayDifficultyTotal !== payload.essay_count) {
      throw new Error('Tổng độ khó tự luận phải bằng số câu tự luận.');
    }

    setMessage(message, 'Đang kiểm tra kho câu hỏi…');
    if (!proposedExamMatrix || proposedExamSignature !== currentExamProposalSignature(payload)) {
      await proposeCurrentExamMatrix();
    }
    const mcqCells = payload.mcq_count ? collectProposedCells(
      'MULTIPLE_CHOICE', payload.mcq_count,
      chapterQuotasFor('MULTIPLE_CHOICE', payload.mcq_count),
      payload.mcq_bloom,
      payload.mcq_difficulty,
    ) : [];
    const essayCells = payload.essay_count ? collectProposedCells(
      'ESSAY', payload.essay_count,
      chapterQuotasFor('ESSAY', payload.essay_count),
      payload.essay_bloom,
      payload.essay_difficulty,
    ) : [];
    let sessionId = document.getElementById('exam-session-select').value || null;
    if (sessionId === '__new__') {
      const name = document.getElementById('exam-session-name').value.trim();
      const startsOn = readExamDate('exam-session-starts-on');
      if (!name || !startsOn) throw new Error('Nhập tên và ngày bắt đầu của đợt thi.');
      const session = await apiRequest('/exams/sessions', {
        method: 'POST',
        body: JSON.stringify({
          subject: payload.subject,
          name,
          academic_year: payload.academic_year,
          starts_on: startsOn,
        }),
      });
      sessionId = session.id;
      await renderExamSessions();
      document.getElementById('exam-session-select').value = sessionId;
    }
    const v2Payload = {
      subject: payload.subject,
      academic_year: payload.academic_year,
      session_id: sessionId,
      exam_date: readExamDate('exam-date') || null,
      shift_label: document.getElementById('exam-shift').value.trim() || null,
      duration_minutes: payload.duration_minutes,
      total_points: payload.total_points,
      overlap_limit: payload.overlap_limit_mcq,
      planned_variants: examNumber('exam-planned-variants'),
      exclude_templates: document.getElementById('exclude-templates').checked,
      mcq: { count: payload.mcq_count, cells: mcqCells },
      essay: { count: payload.essay_count, cells: essayCells },
    };
    const result = await apiRequest('/exams/batches', {
      method: 'POST',
      body: JSON.stringify(v2Payload),
    });

    activeExamBatchId = result.batch_id;
    document.getElementById('exam-batch-info').textContent =
      `Đợt ${result.batch_id} · Tối đa ${result.max_shared_total} câu chung · ` +
      `${result.planned_variants} mã đề dự kiến`;

    document.getElementById('generate-exam-variant').disabled = false;
    setMessage(message, 'Ma trận đã lưu cố định. Khi sinh mã, hệ thống sẽ kiểm tra lại lịch sử trùng và cooldown.');
    refreshExamHistory();
  } catch (error) {
    setMessage(message, error.message, true);
  } finally {
    button.disabled = false;
  }
});

document.getElementById('generate-exam-variant').addEventListener('click', async () => {
  if (!activeExamBatchId) return;

  const button = document.getElementById('generate-exam-variant');
  const message = document.getElementById('exam-message');
  button.disabled = true;

  try {
    const variant = await apiRequest(
      `/exams/batches/${encodeURIComponent(activeExamBatchId)}/variants`,
      { method: 'POST', body: JSON.stringify({}) },
    );

    const preview = document.getElementById('exam-preview');
    preview.classList.remove('hidden');
    preview.innerHTML = variantOutputMarkup(variant, true);
    connectPrintButtons(preview);
    document.getElementById('release-exam-variant').addEventListener('click', async (event) => {
      const releasedBy = document.getElementById('exam-released-by').value.trim();
      if (releasedBy.length < 2) {
        setMessage(message, 'Nhập tên người phát hành trước.', true);
        return;
      }
      const action = event.currentTarget;
      action.disabled = true;
      try {
        await apiRequest(`/exams/variants/${encodeURIComponent(action.dataset.variantId)}/release`, {
          method: 'POST', body: JSON.stringify({ released_by: releasedBy }),
        });
        document.getElementById('variant-status').textContent = 'Trạng thái: Đã phát hành';
        action.disabled = true;
        document.getElementById('discard-exam-variant').disabled = true;
        setMessage(message, `Đã phát hành mã ${variant.code}.`);
      } catch (error) {
        action.disabled = false;
        setMessage(message, error.message, true);
      }
    });
    document.getElementById('discard-exam-variant').addEventListener('click', async (event) => {
      const action = event.currentTarget;
      if (action.dataset.confirm !== 'true') {
        action.dataset.confirm = 'true';
        action.textContent = 'Bấm lần nữa để hủy nháp';
        return;
      }
      action.disabled = true;
      try {
        await apiRequest(`/exams/variants/${encodeURIComponent(action.dataset.variantId)}/discard`, { method: 'POST' });
        document.getElementById('variant-status').textContent = 'Trạng thái: Đã hủy';
        document.getElementById('release-exam-variant').disabled = true;
        setMessage(message, `Đã hủy bản nháp mã ${variant.code}.`);
      } catch (error) {
        action.disabled = false;
        setMessage(message, error.message, true);
      }
    });

    setMessage(
      message,
      `Đã sinh mã ${variant.code} gồm ${variant.question_count} câu.`,
    );
    refreshExamHistory();
    preview.scrollIntoView({ behavior: 'smooth' });
  } catch (error) {
    setMessage(message, error.message, true);
  } finally {
    button.disabled = false;
  }
});

async function initializeApp() {
  apiStatus.textContent = 'Đang kiểm tra API…';
  try {
    await apiRequest('/health', { timeoutMs: 5000 });
    apiStatus.textContent = 'API đang hoạt động';
    apiStatus.classList.add('ok');
    const results = await Promise.allSettled([
      loadSubjects(),
      loadSearchMetadata(),
      refreshQuestionBank(),
    ]);
    await Promise.allSettled([
      renderExamSessions(),
      renderExamChapterQuotas(),
      renderHardUnlockHistory(),
    ]);
    const subjectsResult = results[0];
    if (subjectsResult.status === 'rejected') {
      document.getElementById('subject-message').textContent =
        `Không tải được danh sách môn: ${subjectsResult.reason.message}`;
    }
  } catch (error) {
    apiStatus.textContent = 'Không kết nối được API';
    apiStatus.classList.remove('ok');
    document.getElementById('subject-message').textContent = error.message;
    document.getElementById('bank-list').innerHTML =
      `<div class="empty">${escapeHtml(error.message)}</div>`;
  }
}

initializeApp();


function readExamDate(id) {
  const input = document.getElementById(id);
  const value = input.value.trim();
  if (!value) return '';
  const match = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(value);
  if (!match) throw new Error('Nhập ngày theo định dạng dd/mm/yyyy.');
  const [, day, month, year] = match;
  const date = new Date(Number(year), Number(month) - 1, Number(day));
  if (date.getFullYear() !== Number(year) || date.getMonth() + 1 !== Number(month) || date.getDate() !== Number(day))
    throw new Error('Ngày đã nhập không hợp lệ.');
  return year + '-' + month + '-' + day;
}
document.getElementById('bank-subject').addEventListener('change', () => {
  bankPage = 1;
  refreshQuestionBank();
});
function updateLiveExamSummary() {
  const mcq = selectedExamType('mcq') ? examNumber('exam-mcq-count') : 0;
  const essay = selectedExamType('essay') ? examNumber('exam-essay-count') : 0;
  document.getElementById('exam-live-summary').textContent =
    (mcq + essay) + ' câu · ' + examNumber('exam-points') + ' điểm · ' + examNumber('exam-planned-variants') + ' mã đề';
}
async function updateQualityNote() {
  const subject = document.getElementById('exam-subject').value;
  const note = document.getElementById('exam-quality-note');
  if (!subject) return;
  try {
    const result = await apiRequest('/quality/questions?subject=' + encodeURIComponent(subject));
    if (document.getElementById('exam-subject').value !== subject) return;
    note.textContent = result.template_count.toLocaleString('vi-VN') + ' / ' +
      result.total.toLocaleString('vi-VN') + ' câu theo khuôn. Hãy rà soát nội dung trước khi dùng.';
  } catch {
    note.textContent = 'Chưa tải được thống kê chất lượng câu hỏi.';
  }
}
document.getElementById('exam-subject').addEventListener('change', updateQualityNote);
document.getElementById('exam-panel').addEventListener('input', updateLiveExamSummary);
document.getElementById('exam-panel').addEventListener('change', updateLiveExamSummary);
updateLiveExamSummary();
updateQualityNote();



document.getElementById('subject-select').addEventListener('change', () => {
  const option = subjectSelect.selectedOptions[0];
  if (option?.value) selectSubject({ code: option.value, name: option.dataset.name });
});


document.getElementById('exclude-templates').addEventListener('change', () => {
  activeExamBatchId = null;
  document.getElementById('generate-exam-variant').disabled = true;
  document.getElementById('exam-batch-info').textContent = 'Hãy kiểm tra kho và tạo lại đợt với lựa chọn mới.';
});