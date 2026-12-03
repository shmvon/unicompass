/* Assistance pop-up: open/close, calculators and copy buttons. Loaded on every page;
   does nothing when the pop-up is absent (logged out). */

function openAssistance() {
  var el = document.getElementById('assistanceBackdrop');
  if (el) el.style.display = 'flex';
}

function closeAssistance() {
  var el = document.getElementById('assistanceBackdrop');
  if (el) el.style.display = 'none';
}

document.addEventListener('keydown', function (e) {
  if (e.key === 'Escape') closeAssistance();
});

/* Parse a number typed with a decimal point or comma; returns NaN when empty or invalid. */
function parseCalcNumber(str) {
  if (str === null || str === undefined) return NaN;
  var v = String(str).trim().replace('%', '').replace('€', '').replace(',', '.');
  if (v === '') return NaN;
  return Number(v);
}

function formatPercent(value) {
  if (!isFinite(value)) return '—';
  return (Math.round(value * 100) / 100).toFixed(2);
}

function setResult(id, value) {
  var el = document.getElementById(id);
  if (!el) return;
  el.textContent = isFinite(value) ? formatPercent(value) + '%' : '—';
  el.dataset.copy = isFinite(value) ? formatPercent(value) : '';
}

/* Annualised increase from a total increase over a number of years: (1 + T)^(1/years) - 1 */
function calcTotalIncrease() {
  var total = parseCalcNumber(document.getElementById('calcTotal').value);
  var years = parseCalcNumber(document.getElementById('calcYears').value);
  if (!isFinite(total) || !isFinite(years) || years <= 0 || total <= -100) {
    setResult('calcAnnualResult', NaN);
    return;
  }
  setResult('calcAnnualResult', (Math.pow(1 + total / 100, 1 / years) - 1) * 100);
}

/* Relative increase: absolute increase divided by its base (hourly or monthly wage, same unit) */
function calcRelativeIncrease() {
  var amount = parseCalcNumber(document.getElementById('calcAmount').value);
  var base = parseCalcNumber(document.getElementById('calcBase').value);
  if (!isFinite(amount) || !isFinite(base) || base <= 0) {
    setResult('calcRelativeResult', NaN);
    return;
  }
  setResult('calcRelativeResult', amount / base * 100);
}

/* Copy the number only (without %), ready to paste into a percentage field */
function copyCalcResult(id, btn) {
  var el = document.getElementById(id);
  var text = el ? (el.dataset.copy || '') : '';
  if (!text) return;
  var done = function () {
    btn.classList.add('copied');
    btn.title = 'Copied';
    setTimeout(function () { btn.classList.remove('copied'); btn.title = 'Copy'; }, 1500);
  };
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text); done(); });
  } else {
    fallbackCopy(text);
    done();
  }
}

/* Clipboard fallback for plain http (local test server) */
function fallbackCopy(text) {
  var ta = document.createElement('textarea');
  ta.value = text;
  ta.setAttribute('readonly', '');
  ta.style.position = 'absolute';
  ta.style.left = '-9999px';
  document.body.appendChild(ta);
  ta.select();
  try { document.execCommand('copy'); } catch (e) { /* ignore */ }
  document.body.removeChild(ta);
}
