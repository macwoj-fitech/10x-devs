/* Live behaviour of the History filter grid. The server renders and re-validates the same rules,
   so the page works without this script. Plain DOM calls only, no dependencies. */
(function () {
  var form = document.getElementById('history-form');
  if (!form) {
    return;
  }

  var ACTIVE_PLACE_MODES = ['all_active', 'select_active'];
  var CATEGORY_IDS = ['id_place_actions', 'id_goal_actions', 'id_money_changes'];

  function byId(id) {
    return document.getElementById(id);
  }

  // Keep a copy of every real option the server rendered; the list is rebuilt from it, never
  // hidden. The empty-valued option is only the label shown while the list is greyed out.
  function copyOptions(select) {
    var copy = [];
    for (var i = 0; i < select.options.length; i += 1) {
      if (select.options[i].value !== '') {
        copy.push(select.options[i].cloneNode(true));
      }
    }
    return copy;
  }

  function clearOptions(select) {
    while (select.firstChild) {
      select.removeChild(select.firstChild);
    }
  }

  function wireIdList(modeSelect, idSelect) {
    var allOptions = copyOptions(idSelect);
    var chosen = idSelect.value;

    function update() {
      var mode = modeSelect.value;
      clearOptions(idSelect);
      if (mode.indexOf('select_') !== 0) {
        // "All ...": greyed out, showing the same label as the mode list.
        var label = document.createElement('option');
        label.value = '';
        label.textContent = modeSelect.options[modeSelect.selectedIndex].textContent;
        idSelect.appendChild(label);
        idSelect.disabled = true;
        return;
      }
      var wanted = mode.substring('select_'.length);
      idSelect.disabled = false;
      var kept = false;
      for (var i = 0; i < allOptions.length; i += 1) {
        if (allOptions[i].getAttribute('data-status') === wanted) {
          var option = allOptions[i].cloneNode(true);
          option.selected = false;
          idSelect.appendChild(option);
          if (option.value === chosen) {
            kept = true;
          }
        }
      }
      if (kept) {
        idSelect.value = chosen;
      } else if (idSelect.options.length > 0) {
        idSelect.options[0].selected = true;
      }
      chosen = idSelect.value;
    }

    idSelect.addEventListener('change', function () {
      chosen = idSelect.value;
    });
    modeSelect.addEventListener('change', update);
    update();
  }

  var placesMode = byId('id_places');
  var goalsMode = byId('id_goals');
  wireIdList(placesMode, byId('id_place'));
  wireIdList(goalsMode, byId('id_goal'));

  var earlier = byId('id_include_earlier_active_history');
  function updateEarlier() {
    earlier.disabled = ACTIVE_PLACE_MODES.indexOf(placesMode.value) === -1;
  }
  placesMode.addEventListener('change', updateEarlier);
  updateEarlier();

  var show = byId('history-show');
  var download = byId('history-download');
  function updateButtons() {
    var ticked = false;
    for (var i = 0; i < CATEGORY_IDS.length; i += 1) {
      if (byId(CATEGORY_IDS[i]).checked) {
        ticked = true;
      }
    }
    show.disabled = !ticked;
    download.disabled = !ticked;
  }
  for (var i = 0; i < CATEGORY_IDS.length; i += 1) {
    byId(CATEGORY_IDS[i]).addEventListener('change', updateButtons);
  }
  updateButtons();
})();
