import 'package:flutter/foundation.dart';
import 'package:visionnav_app/services/backend_config.dart';
import 'package:visionnav_app/services/backend_discovery.dart';
import 'package:visionnav_app/services/navigation/navigation_config.dart';
import 'package:visionnav_app/services/saved_settings.dart';

/// Applies LAN auto-discovery without changing production HTTPS behaviour.
class BackendAutoConnect {
  BackendAutoConnect._();

  static bool _running = false;

  /// Discover and, on success, update [BackendConfig] + persist settings.
  static Future<String?> ensureLanBackend({
    void Function(String status)? onProgress,
    bool persist = true,
  }) async {
    final config = BackendConfig.instance;
    if (config.isProduction) {
      onProgress?.call('Production mode uses the configured HTTPS URL.');
      return config.baseUrl;
    }
    if (_running) {
      onProgress?.call('Discovery already running…');
      return null;
    }
    _running = true;
    final discovery = BackendDiscovery();
    try {
      const compileUrl = String.fromEnvironment(
        'VISIONNAV_API_URL',
        defaultValue: '',
      );
      final preferred = <String>[
        config.baseUrl,
        if (compileUrl.trim().isNotEmpty) compileUrl.trim(),
        'http://127.0.0.1:8000',
      ];

      // Fast path: current URL already works.
      onProgress?.call('Checking ${config.baseUrl} …');
      if (await discovery.isReady(config.baseUrl)) {
        return config.baseUrl;
      }

      final found = await discovery.findBackend(
        preferred: preferred,
        onProgress: onProgress,
      );
      if (found == null) return null;

      config.updateSettings(baseUrl: found);
      if (persist && SavedSettings.canPersist) {
        try {
          await SavedSettings(
            environment: config.environment,
            backendUrl: found,
            backendKey: config.apiKey,
            routingKey: routingApiKey,
          ).write();
        } catch (e) {
          debugPrint('Could not persist discovered backend: $e');
        }
      }
      return found;
    } finally {
      discovery.close();
      _running = false;
    }
  }
}
