'use strict';
const form = document.getElementById('login'),
  password = document.getElementById('password'),
  signIn = document.getElementById('sign-in'),
  status = document.getElementById('status');
form.addEventListener('submit', async (e) => {
  e.preventDefault();
  if (signIn.disabled) return;
  signIn.disabled = true;
  status.textContent = 'Signing in...';
  try {
    const r = await fetch('/v1/login', {
      method: 'POST',
      credentials: 'same-origin',
      cache: 'no-store',
      redirect: 'error',
      headers: { 'Content-Type': 'application/json', 'X-ScreenaDoro-Request': '1' },
      body: JSON.stringify({ password: password.value }),
    });
    if (!r.ok) throw new Error(await r.text());
    password.value = '';
    location.replace('/view');
  } catch (e) {
    status.textContent = e.message || 'Sign in failed.';
    password.value = '';
    password.focus();
  } finally {
    signIn.disabled = false;
  }
});
