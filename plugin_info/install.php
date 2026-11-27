<?php
require_once dirname(__FILE__) . '/../../../core/php/core.inc.php';

function mercedesbat_install() {
  config::save('refreshMinutes', 15, 'mercedesbat');
}

function mercedesbat_update() {
}

function mercedesbat_remove() {
}
