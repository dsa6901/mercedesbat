<?php
try {
  require_once __DIR__ . '/../../../../core/php/core.inc.php';
  include_file('core', 'authentification', 'php');
  if (!isConnect('admin')) {
    throw new Exception(__('401 - Accès non autorisé', __FILE__));
  }
  ajax::init();

  if (init('action') == 'login') {
    $n = mercedesbat::login();
    ajax::success($n);
  }
  if (init('action') == 'sync') {
    ajax::success(mercedesbat::sync());
  }
  if (init('action') == 'images') {
    ajax::success(mercedesbat::downloadImages());
  }
  if (init('action') == 'jcicons') {
    ajax::success(mercedesbat::exportJcIcons());
  }
  if (init('action') == 'debug') {
    ajax::success(mercedesbat::debugAttributes());
  }

  throw new Exception(__('Aucune méthode correspondante à', __FILE__) . ' : ' . init('action'));
} catch (Exception $e) {
  ajax::error(displayException($e), $e->getCode());
}
