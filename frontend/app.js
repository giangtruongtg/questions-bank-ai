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
let bankPage = 1;
const BANK_PAGE_SIZE = 50;

async function apiRequest(path, { timeoutMs = 15000, ...options } = {}) {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(`${API_BASE}${path}`, {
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
        .map((item) => `${item.field}: ${item.message}`)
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

  const examSubject = document.getElementById('exam-subject');
  if (examSubject) {
    examSubject.innerHTML = subjects.map((subject) =>
      `<option value="${escapeHtml(subject.code)}">${escapeHtml(subject.code)} · ${escapeHtml(subject.name)}</option>`
    ).join('');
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

  document.getElementById('search-chapter-options').innerHTML = metadata.chapters
    .map((value) => `<option value="${escapeHtml(value)}"></option>`)
    .join('');

  document.getElementById('search-clo-options').innerHTML = metadata.clos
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

function questionCard(question, showScores = true) {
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
        STS ${(question.similarity * 100).toFixed(1)}% ·
        STR ${(question.relevance * 100).toFixed(1)}%
      </span>`
    : '';

  return `
    <article class="result compact-result">
      <div class="result-top">
        <div class="chips">${chips}</div>
        ${score}
      </div>
      <p>${escapeHtml(question.content)}</p>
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
  const pageStatus = document.getElementById('bank-page-status');
  const previousButton = document.getElementById('bank-prev');
  const nextButton = document.getElementById('bank-next');

  try {
    list.innerHTML = '<div class="empty">Đang tải ngân hàng câu hỏi…</div>';
    const result = await apiRequest(
      `/questions?page=${bankPage}&page_size=${BANK_PAGE_SIZE}`,
    );
    const questions = result.items || [];
    const totalPages = Math.max(1, result.total_pages || 1);
    if (bankPage > totalPages) {
      bankPage = totalPages;
      return refreshQuestionBank();
    }
    list.innerHTML = questions.length
      ? questions.map((question) => questionCard(question, false)).join('')
      : '<div class="empty">Chưa có câu hỏi. Hãy thêm câu đầu tiên.</div>';
    count.textContent = Number(result.total || 0).toLocaleString('vi-VN');
    pageStatus.textContent = `Trang ${bankPage} / ${totalPages} · hiện ${questions.length} câu`;
    previousButton.disabled = bankPage <= 1;
    nextButton.disabled = bankPage >= totalPages;
  } catch (error) {
    list.innerHTML = `<div class="empty">${escapeHtml(error.message)}</div>`;
  }
}

document.getElementById('bank-prev').addEventListener('click', () => {
  if (bankPage <= 1) return;
  bankPage -= 1;
  refreshQuestionBank();
});

document.getElementById('bank-next').addEventListener('click', () => {
  bankPage += 1;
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
      limit: 50,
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
    const questions = await apiRequest('/search', {
      method: 'POST',
      body: JSON.stringify({ ...formData, limit: 10 }),
    });

    results.innerHTML = questions.length
      ? questions.map((question) => questionCard(question)).join('')
      : '<div class="empty">Không tìm thấy câu hỏi phù hợp.</div>';
  } catch (error) {
    results.innerHTML = `<div class="empty">${escapeHtml(error.message)}</div>`;
  } finally {
    delete searchForm.dataset.submitting;
    setFormBusy(searchForm, false);
  }
});

document.getElementById('refresh-bank')
  .addEventListener('click', refreshQuestionBank);

// Chuyển tab giữa các panel.
document.querySelectorAll('.tab').forEach((button) => {
  button.addEventListener('click', () => {
    document.querySelectorAll('.tab, .panel').forEach((element) => {
      element.classList.remove('active');
    });

    button.classList.add('active');
    document.getElementById(button.dataset.panel).classList.add('active');

    if (button.dataset.panel === 'bank-panel') refreshQuestionBank();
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

function updateExamMatrixStatuses() {
  updateExamMatrixStatus('exam-mcq-count',
    ['exam-mcq-remember', 'exam-mcq-understand', 'exam-mcq-apply'],
    ['exam-mcq-easy', 'exam-mcq-medium', 'exam-mcq-hard'],
    'exam-mcq-matrix-status');
  updateExamMatrixStatus('exam-essay-count',
    ['exam-essay-understand', 'exam-essay-apply', 'exam-essay-apply-high'],
    ['exam-essay-easy', 'exam-essay-medium', 'exam-essay-hard'],
    'exam-essay-matrix-status');
  const overlap = document.getElementById('exam-overlap');
  overlap.max = String(Math.max(0, examNumber('exam-mcq-count') - 1));
  if (examNumber('exam-overlap') > Number(overlap.max)) {
    overlap.value = overlap.max;
  }
}

document.querySelectorAll('#exam-panel input[type="number"]')
  .forEach((input) => input.addEventListener('input', updateExamMatrixStatuses));
updateExamMatrixStatuses();

function buildExamPayload() {
  return {
    subject: document.getElementById('exam-subject').value,
    academic_year: document.getElementById('exam-year').value.trim(),
    mcq_count: examNumber('exam-mcq-count'),
    mcq_bloom: {
      REMEMBER: examNumber('exam-mcq-remember'),
      UNDERSTAND: examNumber('exam-mcq-understand'),
      APPLY: examNumber('exam-mcq-apply'),
    },
    mcq_difficulty: {
      EASY: examNumber('exam-mcq-easy'),
      MEDIUM: examNumber('exam-mcq-medium'),
      HARD: examNumber('exam-mcq-hard'),
    },
    essay_count: examNumber('exam-essay-count'),
    essay_bloom: {
      UNDERSTAND: examNumber('exam-essay-understand'),
      APPLY: examNumber('exam-essay-apply'),
      APPLY_HIGH: examNumber('exam-essay-apply-high'),
    },
    essay_difficulty: {
      EASY: examNumber('exam-essay-easy'),
      MEDIUM: examNumber('exam-essay-medium'),
      HARD: examNumber('exam-essay-hard'),
    },
    overlap_limit_mcq: examNumber('exam-overlap'),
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
    const result = await apiRequest('/exams/batches', {
      method: 'POST',
      body: JSON.stringify(payload),
    });

    activeExamBatchId = result.batch_id;
    document.getElementById('exam-batch-info').textContent =
      `Đợt ${result.batch_id} · Trắc nghiệm: ` +
      `${result.inventory.mcq_assignable}/${result.inventory.mcq_requested} · ` +
      `Tự luận: ${result.inventory.essay_assignable}/${result.inventory.essay_requested}`;

    document.getElementById('generate-exam-variant').disabled = false;
    setMessage(message, 'Kho đủ câu. Đợt đề đã tạo; có thể sinh một mã đề.');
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
    preview.innerHTML = `
      <div class="exam-paper-heading">
        <strong>ĐỀ THI ${escapeHtml(variant.subject)}</strong>
        <span>Năm học ${escapeHtml(variant.academic_year)} · Mã đề ${escapeHtml(variant.code)}</span>
        <span>Thời gian: ${escapeHtml(variant.duration_minutes)} phút · Tổng điểm: ${escapeHtml(variant.total_points)}</span>
      </div>
      ${(variant.student_questions || []).map((question) => `
        <article class="exam-question">
          <strong>Câu ${question.number}.</strong> ${escapeHtml(question.content)}
          ${(question.options || []).map((option) => `
            <div class="exam-option">${escapeHtml(option.label)}. ${escapeHtml(option.content)}</div>
          `).join('')}
        </article>
      `).join('')}
      <details class="exam-answer-key">
        <summary>Đáp án tham khảo — chỉ dành cho giảng viên</summary>
        ${(variant.answer_key || []).map((item) => `
          <p><strong>Câu ${item.number}:</strong> ${escapeHtml(item.answer || '')}</p>
        `).join('')}
      </details>
      <button class="secondary no-print" type="button" id="print-exam">In đề / Lưu PDF</button>
    `;

    document.getElementById('print-exam')
      .addEventListener('click', () => window.print());

    setMessage(
      message,
      `Đã sinh mã ${variant.code} gồm ${variant.question_count} câu.`,
    );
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
