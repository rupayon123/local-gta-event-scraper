const form = document.querySelector('#subscription-form');
const fields = form.elements;
const endpoint = form.getAttribute('action');
const email = fields.namedItem('email');
const cadence = fields.namedItem('cadence');
const lead = fields.namedItem('lead');
const leadUnit = fields.namedItem('unit');
const category = fields.namedItem('category');
const opportunityType = fields.namedItem('type');
const submit = document.querySelector('#subscribe-button');
const status = document.querySelector('#subscription-status');
const retry = document.querySelector('#subscription-retry');
const privacy = document.querySelector('#subscription-privacy');

const cadenceDescription = {
  daily: 'On days with new matches.',
  weekly: 'On Mondays when there are new matches, Toronto time.',
  monthly: 'On the first of the month when there are new matches, Toronto time.',
};

function selectMode() {
  const calendar = fields.namedItem('mode').value === 'calendar';
  category.disabled = !calendar;
  opportunityType.disabled = calendar;
  document.querySelector('#event-category-field').hidden = !calendar;
  document.querySelector('#opportunity-type-field').hidden = calendar;
}

function updateLeadLimit() {
  lead.max = leadUnit.value === 'weeks' ? '52' : '365';
  if (lead.valueAsNumber > Number(lead.max)) lead.value = lead.max;
}

function updateCadenceHelp() {
  document.querySelector('#cadence-help').textContent = cadenceDescription[cadence.value];
}

function prefillFilters() {
  const params = new URLSearchParams(window.location.search);
  for (const name of ['region', 'date', 'category', 'type', 'price', 'unit', 'cadence']) {
    const field = fields.namedItem(name);
    const value = params.get(name);
    if (Array.from(field.options).some((option) => option.value === value)) field.value = value;
  }
  fields.namedItem('q').value = (params.get('q') || '').slice(0, fields.namedItem('q').maxLength);
  if (params.get('mode') === 'calendar') fields.namedItem('mode').value = 'calendar';
  for (const name of ['accessibility', 'seasonal']) {
    fields.namedItem(name).checked = params.get(name) === '1';
  }
  const startingLead = Number(params.get('lead'));
  if (Number.isFinite(startingLead)) lead.value = String(Math.max(0, Math.trunc(startingLead)));
  selectMode();
  updateLeadLimit();
  updateCadenceHelp();
}

function report(message, state = '') {
  status.textContent = message;
  status.dataset.state = state;
}

async function checkAvailability() {
  const wasFocused = document.activeElement === retry;
  retry.disabled = true;
  report('Checking email alert availability…');
  let available = false;
  try {
    const response = await fetch(endpoint, {cache: 'no-store', redirect: 'error'});
    if (response.ok) {
      const result = await response.json();
      available = result?.enabled === true || result?.available === true;
    }
  } catch {
    // The form stays disabled until the service responds with availability.
  }
  email.disabled = !available;
  submit.disabled = !available;
  privacy.hidden = !available;
  retry.hidden = available;
  retry.disabled = false;
  report(available ? 'Confirm your email to start receiving alerts.' : 'Email signup is temporarily unavailable.');
  if (available && wasFocused && (document.activeElement === retry || document.activeElement === document.body)) {
    email.focus();
  }
}

async function subscribe(event) {
  event.preventDefault();
  if (submit.disabled) return;

  const region = fields.namedItem('region').value;
  const payload = {
    email: email.value.trim(),
    filters: {
      query: fields.namedItem('q').value.trim(),
      regions: region ? [region] : [],
      categories: !category.disabled && category.value ? [category.value] : [],
      mode: fields.namedItem('mode').value,
      cadence: cadence.value,
      opportunityType: opportunityType.disabled ? '' : opportunityType.value,
      price: fields.namedItem('price').value,
      accessibility: fields.namedItem('accessibility').checked,
      seasonal: fields.namedItem('seasonal').checked,
      dateRange: fields.namedItem('date').value,
      minLeadDays: (lead.valueAsNumber || 0) * (leadUnit.value === 'weeks' ? 7 : 1),
    },
  };

  submit.disabled = true;
  email.readOnly = true;
  report('Requesting a confirmation email…');
  try {
    const response = await fetch(endpoint, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
      redirect: 'error',
    });
    const result = await response.json().catch(() => null);
    if (response.ok && result?.ok === true) {
      email.value = '';
      report(result.message || 'Check your inbox for a link to confirm your email.');
    } else {
      const message = typeof result?.error === 'string' ? result.error : 'Could not request a confirmation email. Try again.';
      report(message, 'error');
    }
  } catch {
    report('Could not connect to email alerts. Try again.', 'error');
  } finally {
    email.readOnly = false;
    submit.disabled = false;
  }
}

prefillFilters();
form.addEventListener('change', (event) => {
  if (event.target.name === 'mode') selectMode();
  if (event.target === leadUnit) updateLeadLimit();
  if (event.target === cadence) updateCadenceHelp();
});
form.addEventListener('submit', subscribe);
retry.addEventListener('click', checkAvailability);
checkAvailability();
