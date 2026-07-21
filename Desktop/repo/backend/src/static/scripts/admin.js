'use strict';

const tbody = document.getElementById('users-tbody');
const tableWrap = document.getElementById('users-table-wrap');
const loading = document.getElementById('users-loading');
const createForm = document.getElementById('create-form');
const createError = document.getElementById('create-error');
const createBtn = document.getElementById('create-btn');

async function loadUsers() {
  loading.hidden = false;
  tableWrap.hidden = true;
  try {
    const res = await fetch('/api/admin/users');
    if (!res.ok) throw new Error('Errore nel caricamento utenti');
    const users = await res.json();
    renderUsers(users);
  } catch (err) {
    loading.textContent = err.message;
  }
}

function renderUsers(users) {
  tbody.innerHTML = '';
  users.forEach(u => {
    const tr = document.createElement('tr');
    const isAdmin = u.role === 'admin';
    tr.innerHTML = `
      <td>${escHtml(u.full_name)}</td>
      <td>${escHtml(u.email)}</td>
      <td><span class="role-badge role-badge--${u.role}">${u.role === 'admin' ? 'Amministratore' : 'Operatore'}</span></td>
      <td>
        <button class="delete-btn" data-id="${u.id}" ${isAdmin ? 'disabled title="L\'amministratore principale non può essere eliminato"' : ''}>
          Elimina
        </button>
      </td>
    `;
    tbody.appendChild(tr);
  });

  tbody.querySelectorAll('.delete-btn:not(:disabled)').forEach(btn => {
    btn.addEventListener('click', () => deleteUser(Number(btn.dataset.id)));
  });

  loading.hidden = true;
  tableWrap.hidden = false;
}

async function deleteUser(id) {
  if (!confirm('Eliminare questo utente?')) return;
  const res = await fetch(`/api/admin/users/${id}`, { method: 'DELETE' });
  if (res.ok || res.status === 204) {
    loadUsers();
  } else {
    const data = await res.json().catch(() => ({}));
    alert(data.detail || 'Errore durante l\'eliminazione');
  }
}

createForm.addEventListener('submit', async e => {
  e.preventDefault();
  createError.hidden = true;
  createBtn.disabled = true;
  createBtn.textContent = 'Creazione…';

  const body = {
    full_name: document.getElementById('new-name').value.trim(),
    email: document.getElementById('new-email').value.trim(),
    password: document.getElementById('new-password').value,
    role: document.getElementById('new-role').value,
  };

  try {
    const res = await fetch('/api/admin/users', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (res.ok || res.status === 201) {
      createForm.reset();
      loadUsers();
    } else {
      const data = await res.json().catch(() => ({}));
      createError.textContent = data.detail || 'Errore durante la creazione';
      createError.hidden = false;
    }
  } catch {
    createError.textContent = 'Errore di rete';
    createError.hidden = false;
  } finally {
    createBtn.disabled = false;
    createBtn.textContent = 'Crea utente';
  }
});

function escHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

loadUsers();
