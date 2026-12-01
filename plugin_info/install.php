<?php
require_once dirname(__FILE__) . '/../../../core/php/core.inc.php';

function mercedesbat_install() {
  config::save('refreshMinutes', 30, 'mercedesbat');
}

function mercedesbat_update() {
  // 429 Mercedes en dessous de 30 min : on remonte l'intervalle
  if (intval(config::byKey('refreshMinutes', 'mercedesbat', 15)) < 30) {
    config::save('refreshMinutes', 30, 'mercedesbat');
  }
}

function mercedesbat_remove() {
}
