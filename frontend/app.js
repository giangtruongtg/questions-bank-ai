const API_BASE = `${window.location.protocol}//${window.location.hostname}:8000/api`;

const LABELS = {
  bloom: {
    REMEMBER: 'Nhận biết',
    UNDERSTAND: 'Thông hiểu',
    APPLY: 'Vận dụng',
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

let suggestionTimer;
let suggestionRequestId = 0;

function readForm(form) {
  if (!(form instanceof HTMLFormElement)) {
    throw new TypeError('Không tìm thấy biểu mẫu hợp lệ trên trang.');
  }

  return Object.fromEntries(new FormData(form).entries());
}

async function apiRequest(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
  });

  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || `API trả về lỗi ${response.status}`);
  }

  if (response.status === 204) return null;
  return response.json();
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

function questionCard(question, showScores = true) {
  const metadata = [
    question.subject,
    question.chapter,
    question.clo,
    LABELS.bloom[question.bloom] || question.bloom,
    LABELS.difficulty[question.difficulty] || question.difficulty,
  ];

  const chips = metadata
    .map((value) => `<span class="chip">${escapeHtml(value)}</span>`)
    .join('');

  let score = '';

  if (showScores && question.similarity !== undefined) {
    const strScore = question.relevance ?? question.similarity;

    score = `
      <span class="score">
        STS ${(question.similarity * 100).toFixed(1)}%
        · STR ${(strScore * 100).toFixed(1)}%
      </span>
    `;
  }

  return `
    <article class="result">
      <div class="result-top">
        <div class="chips">${chips}</div>
        ${score}
      </div>
      <p>${escapeHtml(question.content)}</p>
    </article>
  `;
}

async function refreshQuestionBank() {
  const list = document.getElementById('bank-list');
  const count = document.getElementById('total-count');

  try {
    const questions = await apiRequest('/questions');

    list.innerHTML = questions.length
      ? questions.map((question) => questionCard(question, false)).join('')
      : '<div class="empty">Chưa có câu hỏi. Hãy thêm câu đầu tiên.</div>';

    count.textContent = questions.length;
  } catch (error) {
    list.innerHTML = `<div class="empty">${escapeHtml(error.message)}</div>`;
  }
}

async function findDuplicates(formData) {
  if (formData.content.trim().length < 5 || !formData.subject.trim()) {
    return [];
  }

  const result = await apiRequest('/questions/duplicates', {
    method: 'POST',
    body: JSON.stringify({
      content: formData.content,
      subject: formData.subject,
    }),
  });

  return result.matches || [];
}

async function findTopK(formData) {
  if (formData.content.trim().length < 5) return [];

  const payload = {
    query: formData.content.trim(),
    limit: 5,
  };

  if (formData.subject.trim()) payload.subject = formData.subject.trim();
  if (formData.chapter.trim()) payload.chapter = formData.chapter.trim();
  if (formData.clo.trim()) payload.clo = formData.clo.trim();
  if (formData.bloom) payload.bloom = formData.bloom;

  return apiRequest('/search', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

function showTopKSuggestions(matches, loading = false) {
  const panel = document.getElementById('duplicate-warning');

  if (loading) {
    panel.textContent = 'Đang tìm Top-5 câu hỏi gần nghĩa…';
    panel.classList.remove('hidden');
    return;
  }

  if (!matches.length) {
    panel.innerHTML = '<strong>Chưa có câu hỏi phù hợp trong ngân hàng.</strong>';
    panel.classList.remove('hidden');
    return;
  }

  panel.classList.remove('hidden');
  panel.innerHTML = `
    <strong>Top-${matches.length} câu hỏi gần nghĩa</strong>
    <div class="results">
      ${matches.map((question) => questionCard(question)).join('')}
    </div>
  `;
}

function showDuplicateWarning(matches) {
  if (!matches.length) return;

  const panel = document.getElementById('duplicate-warning');
  panel.classList.remove('hidden');
  panel.innerHTML = `
    <strong>Tìm thấy ${matches.length} câu gần trùng. Hãy rà soát trước khi lưu.</strong>
    <div class="results">
      ${matches.map((question) => questionCard(question)).join('')}
    </div>
  `;
}

function scheduleTopKSuggestions() {
  window.clearTimeout(suggestionTimer);

  const requestId = ++suggestionRequestId;

  suggestionTimer = window.setTimeout(async () => {
    try {
      const formData = readForm(questionForm);

      if (formData.content.trim().length < 5) {
        showTopKSuggestions([]);
        return;
      }

      showTopKSuggestions([], true);

      const matches = await findTopK(formData);

      // Bỏ kết quả cũ nếu người dùng đã tiếp tục nhập câu mới.
      if (requestId === suggestionRequestId) {
        showTopKSuggestions(matches);
      }
    } catch (error) {
      if (requestId !== suggestionRequestId) return;

      const panel = document.getElementById('duplicate-warning');
      panel.textContent = `Chưa tìm được câu gần nghĩa: ${error.message}`;
      panel.classList.remove('hidden');
    }
  }, 500);
}

function setMessage(element, message, isError = false) {
  element.textContent = message;
  element.classList.toggle('error', isError);
}

// Đổi giữa các màn hình.
document.querySelectorAll('.tab').forEach((button) => {
  button.addEventListener('click', () => {
    document.querySelectorAll('.tab, .panel').forEach((element) => {
      element.classList.remove('active');
    });

    button.classList.add('active');
    document.getElementById(button.dataset.panel).classList.add('active');

    if (button.dataset.panel === 'bank-panel') {
      refreshQuestionBank();
    }
  });
});

// Khi nhập câu hỏi hoặc metadata, đợi 0,5 giây rồi tìm Top-5.
questionForm
  .querySelector('[name="content"]')
  .addEventListener('input', scheduleTopKSuggestions);

questionForm
  .querySelector('[name="subject"]')
  .addEventListener('input', scheduleTopKSuggestions);

questionForm
  .querySelector('[name="chapter"]')
  .addEventListener('input', scheduleTopKSuggestions);

questionForm
  .querySelector('[name="clo"]')
  .addEventListener('input', scheduleTopKSuggestions);

questionForm
  .querySelector('[name="bloom"]')
  .addEventListener('change', scheduleTopKSuggestions);

// Kiểm tra trùng rồi mới lưu câu hỏi.
questionForm.addEventListener('submit', async (event) => {
  event.preventDefault();

  // Đọc form trước khi gọi API bất đồng bộ.
  const formData = readForm(questionForm);
  const message = document.getElementById('add-message');

  setMessage(message, 'Đang kiểm tra trùng lặp…');

  try {
    const duplicates = await findDuplicates(formData);

    if (duplicates.length) {
      showDuplicateWarning(duplicates);

      const shouldSave = window.confirm(
        `Có ${duplicates.length} câu gần trùng. Bạn vẫn muốn lưu câu hỏi này?`,
      );

      if (!shouldSave) {
        setMessage(message, 'Đã dừng lưu để bạn rà soát câu hỏi tương tự.');
        return;
      }
    }

    setMessage(message, 'Đang tạo embedding và lưu câu hỏi…');

    const created = await apiRequest('/questions', {
      method: 'POST',
      body: JSON.stringify(formData),
    });

    setMessage(message, `Đã lưu câu hỏi #${created.id}.`);
    questionForm.reset();

    document.getElementById('duplicate-warning').classList.add('hidden');

    await refreshQuestionBank();
  } catch (error) {
    setMessage(message, error.message, true);
  }
});

// Tìm kiếm ngữ nghĩa ở tab Tìm kiếm.
searchForm.addEventListener('submit', async (event) => {
  event.preventDefault();

  const formData = readForm(searchForm);

  ['subject', 'chapter', 'clo', 'bloom', 'difficulty'].forEach((key) => {
    if (!formData[key]) delete formData[key];
  });

  const results = document.getElementById('search-results');
  results.innerHTML = '<div class="empty">Đang tìm kiếm…</div>';

  try {
    const questions = await apiRequest('/search', {
      method: 'POST',
      body: JSON.stringify({ ...formData, limit: 10 }),
    });

    results.innerHTML = questions.length
      ? questions.map((question) => questionCard(question)).join('')
      : '<div class="empty">Không tìm thấy câu hỏi phù hợp.</div>';
  } catch (error) {
    results.innerHTML = `<div class="empty">${escapeHtml(error.message)}</div>`;
  }
});

document
  .getElementById('refresh-bank')
  .addEventListener('click', refreshQuestionBank);

// Kiểm tra API và tải ngân hàng câu hỏi khi mở trang.
apiRequest('/health')
  .then(() => {
    apiStatus.textContent = 'API đang hoạt động';
    apiStatus.classList.add('ok');
  })
  .catch(() => {
    apiStatus.textContent = 'Không kết nối được API';
    apiStatus.classList.remove('ok');
  });

refreshQuestionBank();