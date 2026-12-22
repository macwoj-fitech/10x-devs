/* Small helpers for every page's forms. The server validates and enforces everything again, so
   each page works without this script. Plain DOM calls only, no dependencies, no arithmetic on
   amounts: the server renders the limits as decimal strings and this script only copies them. */
(function () {
  // Limit hint on the money page: show how much a withdrawal or a fee may take.
  function field(form, name) {
    return form.querySelector('[name="' + name + '"]');
  }

  function selectedText(select) {
    var option = select.options[select.selectedIndex];
    return option ? option.textContent : '';
  }

  function wireLimitForm(form, limits) {
    var amount = field(form, 'amount');
    var place = field(form, 'place');
    var hint = form.querySelector('[data-limit-hint]');
    if (!amount || !place || !hint) {
      return;
    }
    var kind = form.getAttribute('data-limit-form');
    var goal = field(form, 'goal');
    var mode = field(form, kind === 'entry' ? 'entry_type' : 'action');
    if (!mode || (kind === 'movements' && !goal)) {
      return;
    }

    function clear() {
      amount.removeAttribute('max');
      hint.hidden = true;
      hint.textContent = '';
    }

    function apply(limit, text) {
      amount.max = limit;
      hint.textContent = text;
      hint.hidden = false;
    }

    function update() {
      var limit;
      if (kind === 'movements' && mode.value === 'withdrawal') {
        var byPlace = (limits.goalPlace || {})[goal.value] || {};
        limit = byPlace[place.value] || '0.00';
        apply(limit, 'Available: ' + limit + ' in ' + selectedText(place));
      } else if (kind === 'entry' && mode.value === 'fee') {
        limit = (limits.place || {})[place.value] || '0.00';
        apply(limit, 'Fee limit: ' + limit + ' (place total)');
      } else {
        clear();
      }
    }

    var controls = [mode, place];
    if (goal) {
      controls.push(goal);
    }
    for (var i = 0; i < controls.length; i += 1) {
      controls[i].addEventListener('change', update);
    }
    // The page is re-rendered after a form error with the posted choices selected, and a browser
    // may restore choices on back navigation, so read the current selects, never defaults.
    update();
    window.addEventListener('pageshow', update);
  }

  var limitsElement = document.getElementById('money-limits');
  if (limitsElement) {
    var limits = JSON.parse(limitsElement.textContent);
    var limitForms = document.querySelectorAll('form[data-limit-form]');
    for (var i = 0; i < limitForms.length; i += 1) {
      wireLimitForm(limitForms[i], limits);
    }
  }

  // Auto-advance in the date and time parts: a typed part that is full moves to the next one.
  // Only typed characters count, so the spinner and the arrow keys do not move the focus.
  document.addEventListener('input', function (event) {
    var input = event.target;
    if (event.inputType !== 'insertText' || !input.matches || !input.matches('.date-parts input')) {
      return;
    }
    var max = input.getAttribute('max');
    if (!max || !/^\d+$/.test(input.value) || input.value.length !== max.length) {
      return;
    }
    var parts = input.closest('.date-parts').querySelectorAll('input');
    for (var i = 0; i < parts.length - 1; i += 1) {
      if (parts[i] === input) {
        parts[i + 1].focus();
        parts[i + 1].select();
        return;
      }
    }
  });

  // Double-submit guard: a second submit of a POST form is cancelled, and the submit buttons are
  // disabled once the event is over (a disabled button would not be sent with the form).
  function submitButtons(form) {
    return form.querySelectorAll('button[type="submit"], button:not([type]), input[type="submit"]');
  }

  document.addEventListener('submit', function (event) {
    var form = event.target;
    if (!form.tagName || form.tagName !== 'FORM' || form.method.toLowerCase() !== 'post') {
      return;
    }
    if (form.hasAttribute('data-submitting')) {
      event.preventDefault();
      return;
    }
    if (event.defaultPrevented) {
      return;
    }
    form.setAttribute('data-submitting', '');
    window.setTimeout(function () {
      var buttons = submitButtons(form);
      for (var i = 0; i < buttons.length; i += 1) {
        buttons[i].disabled = true;
        buttons[i].setAttribute('data-guarded', '');
      }
    }, 0);
  });

  // Back navigation can bring a submitted page back from the cache: make it usable again.
  window.addEventListener('pageshow', function (event) {
    if (!event.persisted) {
      return;
    }
    var forms = document.querySelectorAll('form[data-submitting]');
    for (var i = 0; i < forms.length; i += 1) {
      forms[i].removeAttribute('data-submitting');
    }
    var guarded = document.querySelectorAll('[data-guarded]');
    for (var j = 0; j < guarded.length; j += 1) {
      guarded[j].disabled = false;
      guarded[j].removeAttribute('data-guarded');
    }
  });
})();
