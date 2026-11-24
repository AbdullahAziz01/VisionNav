import 'package:flutter_test/flutter_test.dart';
import 'package:visionnav_app/services/backend_discovery.dart';

void main() {
  test('normalizes beacon and host strings to http base URLs', () {
    expect(
      BackendDiscovery.normalizeBase('http://10.0.0.5:8000'),
      'http://10.0.0.5:8000',
    );
    expect(
      BackendDiscovery.normalizeBase('10.97.36.90:8000'),
      'http://10.97.36.90:8000',
    );
    expect(BackendDiscovery.normalizeBase(''), isNull);
  });

  test('parses VISIONNAV_READY beacon payloads', () {
    expect(
      BackendDiscovery.parseBeacon('VISIONNAV_READY http://10.97.36.90:8000'),
      'http://10.97.36.90:8000',
    );
    expect(BackendDiscovery.parseBeacon('hello'), isNull);
  });
}
