const state = {
  user: null,
  persons: [],
  relations: []
};

const authPanel = document.getElementById('authPanel');
const treePanel = document.getElementById('treePanel');
const userInfo = document.getElementById('userInfo');
const canvas = document.getElementById('canvas');
const linkLayer = document.getElementById('linkLayer');
const personCardTemplate = document.getElementById('personCardTemplate');

const emailEl = document.getElementById('email');
const passwordEl = document.getElementById('password');
const registerBtn = document.getElementById('registerBtn');
const loginBtn = document.getElementById('loginBtn');
const logoutBtn = document.getElementById('logoutBtn');

const fullNameEl = document.getElementById('fullName');
const birthDateEl = document.getElementById('birthDate');
const genderEl = document.getElementById('gender');
const photoUrlEl = document.getElementById('photoUrl');
const addPersonBtn = document.getElementById('addPersonBtn');

const fromPersonEl = document.getElementById('fromPerson');
const toPersonEl = document.getElementById('toPerson');
const relationTypeEl = document.getElementById('relationType');
const addRelationBtn = document.getElementById('addRelationBtn');

async function api(url, options = {}) {
  const response = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...options
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || 'Request failed');
  return payload;
}

function setAuthUI() {
  const isLoggedIn = Boolean(state.user);
  authPanel.classList.toggle('hidden', isLoggedIn);
  treePanel.classList.toggle('hidden', !isLoggedIn);
  userInfo.textContent = isLoggedIn ? `Вы вошли как: ${state.user.email}` : '';
}

function fillRelationSelectors() {
  const opts = state.persons
    .map((p) => `<option value="${p.id}">${p.full_name}</option>`)
    .join('');
  fromPersonEl.innerHTML = `<option value="">От кого</option>${opts}`;
  toPersonEl.innerHTML = `<option value="">К кому</option>${opts}`;
}

async function loadTree() {
  const tree = await api('/api/tree');
  state.persons = tree.persons;
  state.relations = tree.relations;
  render();
}

function relationColor(type) {
  return (
    {
      parent: '#5e81f4',
      child: '#09a87f',
      spouse: '#b15cff',
      sibling: '#ff8f40'
    }[type] || '#6f7d9e'
  );
}

function drawRelations() {
  const byId = new Map(state.persons.map((p) => [p.id, p]));
  linkLayer.innerHTML = '';
  state.relations.forEach((r) => {
    const from = byId.get(r.from_person_id);
    const to = byId.get(r.to_person_id);
    if (!from || !to) return;

    const x1 = from.x + 90;
    const y1 = from.y + 50;
    const x2 = to.x + 90;
    const y2 = to.y + 50;

    const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    line.setAttribute('x1', x1);
    line.setAttribute('y1', y1);
    line.setAttribute('x2', x2);
    line.setAttribute('y2', y2);
    line.setAttribute('stroke', relationColor(r.relation_type));
    line.setAttribute('stroke-width', '3');
    line.setAttribute('stroke-linecap', 'round');
    linkLayer.appendChild(line);

    const label = document.createElementNS('http://www.w3.org/2000/svg', 'text');
    label.setAttribute('x', (x1 + x2) / 2);
    label.setAttribute('y', (y1 + y2) / 2 - 4);
    label.setAttribute('class', 'relation-label');
    label.textContent = r.relation_type;
    linkLayer.appendChild(label);
  });
}

function createDragHandlers(card, person) {
  card.addEventListener('dragstart', (e) => {
    e.dataTransfer.setData('person-id', String(person.id));
  });

  canvas.addEventListener('dragover', (e) => e.preventDefault());
  canvas.addEventListener('drop', async (e) => {
    e.preventDefault();
    const id = Number(e.dataTransfer.getData('person-id'));
    if (!id) return;
    const bounds = canvas.getBoundingClientRect();
    const x = e.clientX - bounds.left - 90;
    const y = e.clientY - bounds.top - 50;
    try {
      await api(`/api/persons/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ x: Math.max(0, x), y: Math.max(0, y) })
      });
      await loadTree();
    } catch (err) {
      alert(err.message);
    }
  });
}

function render() {
  canvas.innerHTML = '';
  fillRelationSelectors();

  state.persons.forEach((person) => {
    const node = personCardTemplate.content.cloneNode(true);
    const card = node.querySelector('.person-card');
    card.style.left = `${person.x}px`;
    card.style.top = `${person.y}px`;
    card.querySelector('h3').textContent = person.full_name;
    card.querySelector('.meta').textContent = [person.birth_date, person.gender].filter(Boolean).join(' • ') || '—';
    const img = card.querySelector('img');
    img.src = person.photo_url || 'https://cdn-icons-png.flaticon.com/512/149/149071.png';

    card.querySelector('.delete-btn').addEventListener('click', async () => {
      if (!confirm('Удалить человека и его связи?')) return;
      try {
        await api(`/api/persons/${person.id}`, { method: 'DELETE' });
        await loadTree();
      } catch (err) {
        alert(err.message);
      }
    });

    createDragHandlers(card, person);
    canvas.appendChild(node);
  });

  drawRelations();
}

registerBtn.addEventListener('click', async () => {
  try {
    state.user = await api('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify({ email: emailEl.value, password: passwordEl.value })
    });
    setAuthUI();
    await loadTree();
  } catch (err) {
    alert(err.message);
  }
});

loginBtn.addEventListener('click', async () => {
  try {
    state.user = await api('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email: emailEl.value, password: passwordEl.value })
    });
    setAuthUI();
    await loadTree();
  } catch (err) {
    alert(err.message);
  }
});

logoutBtn.addEventListener('click', async () => {
  await api('/api/auth/logout', { method: 'POST' });
  state.user = null;
  state.persons = [];
  state.relations = [];
  setAuthUI();
  render();
});

addPersonBtn.addEventListener('click', async () => {
  if (!fullNameEl.value.trim()) return alert('Введите имя');
  const count = state.persons.length;
  const x = 40 + (count % 5) * 200;
  const y = 40 + Math.floor(count / 5) * 160;
  try {
    await api('/api/persons', {
      method: 'POST',
      body: JSON.stringify({
        full_name: fullNameEl.value,
        birth_date: birthDateEl.value,
        gender: genderEl.value,
        photo_url: photoUrlEl.value,
        x,
        y
      })
    });
    fullNameEl.value = '';
    birthDateEl.value = '';
    genderEl.value = '';
    photoUrlEl.value = '';
    await loadTree();
  } catch (err) {
    alert(err.message);
  }
});

addRelationBtn.addEventListener('click', async () => {
  if (!fromPersonEl.value || !toPersonEl.value) return alert('Выберите двух людей');
  try {
    await api('/api/relations', {
      method: 'POST',
      body: JSON.stringify({
        from_person_id: Number(fromPersonEl.value),
        to_person_id: Number(toPersonEl.value),
        relation_type: relationTypeEl.value
      })
    });
    await loadTree();
  } catch (err) {
    alert(err.message);
  }
});

(async function boot() {
  try {
    const me = await api('/api/auth/me');
    state.user = me.user;
    setAuthUI();
    if (state.user) await loadTree();
  } catch {
    setAuthUI();
  }
})();
