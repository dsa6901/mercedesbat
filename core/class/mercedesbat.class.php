<?php
/* Plugin Mercedes Batterie - lecture seule de l'etat de charge (compte Mercedes me) */

require_once __DIR__ . '/../../../../core/php/core.inc.php';

class mercedesbat extends eqLogic {

  /* ---------- Dependances ---------- */

  public static function dependancy_info() {
    $return = array();
    $return['log'] = log::getPathToLog(__CLASS__ . '_update');
    $return['progress_file'] = jeedom::getTmpFolder(__CLASS__) . '/dependance';
    $py = __DIR__ . '/../../resources/venv/bin/python3';
    $return['state'] = 'nok';
    if (file_exists($return['progress_file'])) {
      $return['state'] = 'in_progress';
    } elseif (file_exists($py)) {
      exec(escapeshellarg($py) . ' -c "import requests, google.protobuf, websocket" 2>&1', $o, $rc);
      if ($rc == 0) {
        $return['state'] = 'ok';
      }
    }
    return $return;
  }

  public static function dependancy_install() {
    log::remove(__CLASS__ . '_update');
    return array(
      'script' => __DIR__ . '/../../resources/install_apt.sh ' . jeedom::getTmpFolder(__CLASS__) . '/dependance',
      'log' => log::getPathToLog(__CLASS__ . '_update')
    );
  }

  /* ---------- Appel du script Python ---------- */

  private static function dataDir() {
    $dir = __DIR__ . '/../../data';
    if (!is_dir($dir)) {
      mkdir($dir, 0770, true);
    }
    return realpath($dir);
  }

  private static function runPython($action, $env = array()) {
    $py = __DIR__ . '/../../resources/venv/bin/python3';
    $script = __DIR__ . '/../../resources/mercedes.py';
    if (!file_exists($py)) {
      return array('ok' => false, 'error' => __('Dépendances non installées', __FILE__));
    }
    $cmd = escapeshellarg($py) . ' ' . escapeshellarg($script) . ' ' . escapeshellarg($action) . ' ' . escapeshellarg(self::dataDir());
    $desc = array(1 => array('pipe', 'w'), 2 => array('pipe', 'w'));
    $proc = proc_open($cmd, $desc, $pipes, null, array_merge(array('PATH' => '/usr/bin:/bin', 'LANG' => 'C.UTF-8'), $env));
    if (!is_resource($proc)) {
      return array('ok' => false, 'error' => 'proc_open impossible');
    }
    $stdout = stream_get_contents($pipes[1]);
    $stderr = stream_get_contents($pipes[2]);
    fclose($pipes[1]);
    fclose($pipes[2]);
    proc_close($proc);
    if (trim($stderr) != '') {
      log::add(__CLASS__, 'debug', 'stderr : ' . substr($stderr, 0, 2000));
    }
    $res = json_decode(trim($stdout), true);
    if (!is_array($res)) {
      return array('ok' => false, 'error' => 'Réponse invalide : ' . substr($stdout . $stderr, 0, 300));
    }
    return $res;
  }

  public static function downloadImages() {
    $dir = __DIR__ . '/../../../../data/mercedesbat';
    if (!is_dir($dir)) {
      mkdir($dir, 0775, true);
    }
    $res = self::runPython('images', array('MB_IMG_DIR' => realpath($dir)));
    if (empty($res['ok'])) {
      throw new Exception(isset($res['error']) ? $res['error'] : 'Erreur');
    }
    return $res['images'];
  }

  /* Copie les icones dans les "Images Persos" de Jeedom Connect */
  public static function exportJcIcons() {
    $dest = __DIR__ . '/../../../JeedomConnect/data/img/user_files';
    if (!is_dir($dest)) {
      throw new Exception(__('Jeedom Connect introuvable', __FILE__));
    }
    $n = array();
    foreach (glob(__DIR__ . '/../../desktop/img/battery/*.png') as $f) {
      $to = $dest . '/mb_' . basename($f);
      if (copy($f, $to)) {
        $n[] = basename($to);
      }
    }
    foreach (glob(__DIR__ . '/../../../../data/mercedesbat/*/*_car.png') as $f) {
      $to = $dest . '/mb_car_' . basename(dirname($f)) . '.png';
      if (copy($f, $to)) {
        $n[] = basename($to);
      }
    }
    return $n;
  }

  /* ---------- Connexion et synchronisation ---------- */

  public static function login() {
    $email = trim(config::byKey('email', __CLASS__));
    $password = config::byKey('password', __CLASS__);
    if ($email == '' || $password == '') {
      throw new Exception(__('Renseignez l\'e-mail et le mot de passe Mercedes puis sauvegardez', __FILE__));
    }
    log::add(__CLASS__, 'info', 'Connexion au compte Mercedes');
    $res = self::runPython('login', array('MB_EMAIL' => $email, 'MB_PASSWORD' => $password));
    if (empty($res['ok'])) {
      log::add(__CLASS__, 'error', 'Connexion Mercedes échouée : ' . $res['error']);
      throw new Exception($res['error']);
    }
    config::save('lastAuthError', '', __CLASS__);
    self::applyVehicles($res['vehicles']);
    return count($res['vehicles']);
  }

  public static function sync() {
    $res = self::runPython('status');
    if (empty($res['ok']) && !empty($res['auth_required']) && config::byKey('password', __CLASS__) != '') {
      // Jeton expire : reconnexion automatique, au plus une fois par heure
      $last = intval(config::byKey('lastAutoLogin', __CLASS__, 0));
      if (time() - $last > 3600) {
        config::save('lastAutoLogin', time(), __CLASS__);
        try {
          self::login();
          return true;
        } catch (Exception $e) {
          config::save('lastAuthError', $e->getMessage(), __CLASS__);
          return false;
        }
      }
    }
    if (empty($res['ok'])) {
      log::add(__CLASS__, 'warning', 'Lecture Mercedes impossible : ' . $res['error']);
      return false;
    }
    self::applyVehicles($res['vehicles']);
    return true;
  }

  public static function debugAttributes() {
    return self::runPython('debug');
  }

  private static function applyVehicles($vehicles) {
    foreach ($vehicles as $v) {
      $eq = eqLogic::byLogicalId($v['vin'], __CLASS__);
      if (!is_object($eq)) {
        $eq = new mercedesbat();
        $eq->setEqType_name(__CLASS__);
        $eq->setLogicalId($v['vin']);
        $eq->setName('Mercedes ' . substr($v['vin'], -6));
        $eq->setIsEnable(1);
        $eq->setIsVisible(1);
        $eq->setCategory('energy', 1);
        $eq->save();
        log::add(__CLASS__, 'info', 'Véhicule ajouté : ' . $eq->getName());
      }
      if (!$eq->getIsEnable()) {
        continue;
      }
      if (!empty($v['error'])) {
        log::add(__CLASS__, 'warning', $eq->getName() . ' : ' . $v['error']);
        if (!empty($v['diag'])) {
          log::add(__CLASS__, 'debug', $eq->getName() . ' diag : ' . json_encode($v['diag']));
        }
        continue;
      }
      // Ne jamais remplacer une mesure par une mesure plus ancienne
      $tsNew = self::tsToEpoch($v['timestamp']);
      $tsOld = intval($eq->getConfiguration('lastSocTs', 0));
      if ($tsNew > 0 && $tsOld > 0 && $tsNew < $tsOld) {
        log::add(__CLASS__, 'warning', $eq->getName() . ' : mesure plus ancienne ignorée (' . self::formatTs($v['timestamp']) . ')');
        continue;
      }
      if ($tsNew > 0 && $tsNew != $tsOld) {
        $eq->setConfiguration('lastSocTs', $tsNew);
        $eq->save(true);
      }
      if ($v['soc'] !== null) {
        $eq->checkAndUpdateCmd('soc', round($v['soc']));
      }
      if ($v['range'] !== null) {
        $eq->checkAndUpdateCmd('range', round($v['range']));
      }
      if ($v['charging'] !== null) {
        $eq->checkAndUpdateCmd('charging', $v['charging'] ? 1 : 0);
      }
      $eq->checkAndUpdateCmd('chargingText', self::chargeText($v));
      $eq->checkAndUpdateCmd('lastUpdate', self::formatTs($v['timestamp']));
      log::add(__CLASS__, 'debug', $eq->getName() . ' : ' . json_encode($v));
    }
  }

  private static function chargeText($v) {
    if (!empty($v['charging'])) {
      return 'En charge';
    }
    if ($v['soc'] !== null && $v['soc'] >= 99) {
      return 'Chargée';
    }
    return 'Pas en charge';
  }

  private static function tsToEpoch($ts) {
    if (!$ts) {
      return 0;
    }
    if (is_numeric($ts)) {
      $n = floatval($ts);
      return intval($n > 100000000000 ? $n / 1000 : $n); // ms ou s
    }
    $t = strtotime($ts);
    return $t ? $t : 0;
  }

  private static function formatTs($ts) {
    $t = self::tsToEpoch($ts);
    return date('d/m/Y H:i', $t ? $t : time());
  }

  public static function cron() {
    $every = max(15, intval(config::byKey('refreshMinutes', __CLASS__, 30)));
    if (intval(date('i')) % $every != 0) {
      return;
    }
    if (count(eqLogic::byType(__CLASS__, true)) == 0) {
      return;
    }
    self::sync();
  }

  /* ---------- Commandes ---------- */

  public function postSave() {
    $defs = array(
      array('soc', 'Batterie', 'info', 'numeric', '%', 'BATTERY', 1),
      array('range', 'Autonomie électrique', 'info', 'numeric', 'km', 'GENERIC_INFO', 1),
      array('charging', 'En charge', 'info', 'binary', '', 'GENERIC_INFO', 1),
      array('chargingText', 'État de charge', 'info', 'string', '', 'GENERIC_INFO', 1),
      array('lastUpdate', 'Dernière mise à jour', 'info', 'string', '', 'GENERIC_INFO', 0),
      array('refresh', 'Rafraîchir', 'action', 'other', '', '', 1),
    );
    $order = 0;
    foreach ($defs as $d) {
      $cmd = $this->getCmd(null, $d[0]);
      if (!is_object($cmd)) {
        $cmd = new mercedesbatCmd();
        $cmd->setLogicalId($d[0]);
        $cmd->setEqLogic_id($this->getId());
        $cmd->setName($d[1]);
        $cmd->setType($d[2]);
        $cmd->setSubType($d[3]);
        $cmd->setUnite($d[4]);
        if ($d[5] != '') {
          $cmd->setGeneric_type($d[5]);
        }
        $cmd->setIsVisible($d[6]);
        $cmd->setIsHistorized($d[0] == 'soc' ? 1 : 0);
        $cmd->setOrder($order);
        $cmd->save();
      }
      $order++;
    }
  }
}

class mercedesbatCmd extends cmd {
  public function dontRemoveCmd() {
    return true;
  }

  public function execute($_options = array()) {
    if ($this->getLogicalId() == 'refresh') {
      mercedesbat::sync();
    }
  }
}
