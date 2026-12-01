<?php
require_once dirname(__FILE__) . '/../../../core/php/core.inc.php';
include_file('core', 'authentification', 'php');
if (!isConnect()) {
  include_file('desktop', '404', 'php');
  die();
}
?>
<form class="form-horizontal">
  <fieldset>
    <div class="form-group">
      <label class="col-md-4 control-label">{{E-mail du compte Mercedes}}</label>
      <div class="col-md-4">
        <input class="configKey form-control" data-l1key="email" autocomplete="off"/>
      </div>
    </div>
    <div class="form-group">
      <label class="col-md-4 control-label">{{Mot de passe Mercedes}}</label>
      <div class="col-md-4">
        <input type="password" class="configKey form-control" data-l1key="password" autocomplete="new-password"/>
      </div>
    </div>
    <div class="form-group">
      <label class="col-md-4 control-label">{{Rafraîchissement (minutes)}}</label>
      <div class="col-md-2">
        <select class="configKey form-control" data-l1key="refreshMinutes">
          <option value="15">15</option>
          <option value="30">30</option>
          <option value="60">60</option>
        </select>
        <div class="help-block">{{Mercedes bloque les connexions trop fréquentes : 30 min conseillé.}}</div>
      </div>
    </div>
    <div class="form-group">
      <label class="col-md-4 control-label">{{Connexion}}</label>
      <div class="col-md-4">
        <a class="btn btn-success" id="bt_mercedesbatLogin"><i class="fas fa-sign-in-alt"></i> {{Sauvegarder puis se connecter}}</a>
        <div class="help-block">{{Lecture seule : le plugin ne peut rien commander sur la voiture.}}</div>
      </div>
    </div>
  </fieldset>
</form>
<script>
document.getElementById('bt_mercedesbatLogin').addEventListener('click', function () {
  var notify = function (msg, level) {
    if (window.jeedomUtils && jeedomUtils.showAlert) { jeedomUtils.showAlert({message: msg, level: level}); }
    else if ($('#div_alert').showAlert) { $('#div_alert').showAlert({message: msg, level: level}); }
    else { alert(msg); }
  };
  var doLogin = function () {
    notify('{{Connexion au compte Mercedes en cours...}}', 'info');
    $.ajax({
      type: 'POST',
      url: 'plugins/mercedesbat/core/ajax/mercedesbat.ajax.php',
      data: {action: 'login'},
      dataType: 'json',
      global: false,
      error: function (request, status, error) { notify('{{Erreur : }}' + error, 'danger'); },
      success: function (data) {
        if (data.state != 'ok') { notify(data.result, 'danger'); return; }
        notify('{{Connexion réussie, véhicule(s) trouvé(s) : }}' + data.result, 'success');
      }
    });
  };
  var saveBtn = document.getElementById('bt_savePluginConfig');
  if (typeof savePluginConfig === 'function') {
    savePluginConfig({success: doLogin});
  } else if (saveBtn) {
    saveBtn.click();
    setTimeout(doLogin, 2000);
  } else {
    doLogin();
  }
});
</script>
