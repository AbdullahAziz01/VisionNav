import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

/// Finds a VisionNav backend on the same Wi-Fi without hard-coding the PC IP.
///
/// Strategy (development / LAN only):
/// 1. Probe candidate URLs (current, compile-time, last known).
/// 2. UDP beacon discover (laptop runs tools/visionnav_lan_beacon.py).
/// 3. Parallel scan of the phone's /24 subnet for :8000/ready.
class BackendDiscovery {
  BackendDiscovery({
    this.httpPort = 8000,
    this.beaconPort = 41234,
    this.probeTimeout = const Duration(milliseconds: 450),
    this.scanConcurrency = 32,
    http.Client? client,
  }) : _client = client ?? http.Client();

  final int httpPort;
  final int beaconPort;
  final Duration probeTimeout;
  final int scanConcurrency;
  final http.Client _client;

  static const _readyPath = '/ready';

  /// Returns a working base URL like `http://10.97.36.90:8000`, or null.
  Future<String?> findBackend({
    List<String> preferred = const [],
    void Function(String status)? onProgress,
  }) async {
    final tried = <String>{};

    Future<String?> tryUrl(String raw) async {
      final url = normalizeBase(raw);
      if (url == null || !tried.add(url)) return null;
      onProgress?.call('Checking $url …');
      if (await isReady(url)) return url;
      return null;
    }

    for (final candidate in preferred) {
      final hit = await tryUrl(candidate);
      if (hit != null) return hit;
    }

    onProgress?.call('Listening for laptop beacon…');
    final fromBeacon = await _discoverViaUdp();
    if (fromBeacon != null) {
      final hit = await tryUrl(fromBeacon);
      if (hit != null) return hit;
    }

    final lanIps = await _localIpv4s();
    for (final ip in lanIps) {
      onProgress?.call('Scanning Wi-Fi near $ip …');
      final found = await _scanSubnet(ip, tried, onProgress);
      if (found != null) return found;
    }
    return null;
  }

  Future<bool> isReady(String baseUrl) async {
    try {
      final response = await _client
          .get(Uri.parse('$baseUrl$_readyPath'))
          .timeout(probeTimeout);
      if (response.statusCode != 200) return false;
      final body = response.body.toLowerCase();
      return body.contains('ready') || body.contains('"api"');
    } catch (_) {
      return false;
    }
  }

  Future<String?> _discoverViaUdp() async {
    RawDatagramSocket? socket;
    try {
      socket = await RawDatagramSocket.bind(InternetAddress.anyIPv4, 0);
      socket.broadcastEnabled = true;
      socket.readEventsEnabled = true;

      final completer = Completer<String?>();
      late StreamSubscription<RawSocketEvent> sub;
      Timer? timer;

      void finish(String? value) {
        if (!completer.isCompleted) completer.complete(value);
      }

      sub = socket.listen((event) {
        if (event != RawSocketEvent.read) return;
        final dg = socket!.receive();
        if (dg == null) return;
        final text = utf8.decode(dg.data, allowMalformed: true).trim();
        final url = parseBeacon(text);
        if (url != null) finish(url);
      });

      final probe = utf8.encode('VISIONNAV_DISCOVER');
      for (final target in <InternetAddress>[
        InternetAddress('255.255.255.255'),
        ...await _subnetBroadcasts(),
      ]) {
        try {
          socket.send(probe, target, beaconPort);
        } catch (_) {}
      }

      timer = Timer(const Duration(seconds: 2), () => finish(null));
      final result = await completer.future;
      await sub.cancel();
      timer.cancel();
      return result;
    } catch (_) {
      return null;
    } finally {
      socket?.close();
    }
  }

  Future<String?> _scanSubnet(
    String localIp,
    Set<String> tried,
    void Function(String status)? onProgress,
  ) async {
    final parts = localIp.split('.');
    if (parts.length != 4) return null;
    final prefix = '${parts[0]}.${parts[1]}.${parts[2]}';
    final hosts = <String>[
      for (var i = 1; i <= 254; i++) '$prefix.$i',
    ];

    for (var start = 0; start < hosts.length; start += scanConcurrency) {
      final chunk = hosts.skip(start).take(scanConcurrency);
      onProgress?.call(
        'Scanning $prefix.* (${start + 1}-${start + chunk.length})…',
      );
      final futures = chunk.map((host) async {
        final url = 'http://$host:$httpPort';
        if (!tried.add(url)) return null;
        if (await isReady(url)) return url;
        return null;
      });
      final results = await Future.wait(futures);
      for (final hit in results) {
        if (hit != null) return hit;
      }
    }
    return null;
  }

  Future<List<String>> _localIpv4s() async {
    final ips = <String>[];
    try {
      for (final iface in await NetworkInterface.list(
        type: InternetAddressType.IPv4,
        includeLinkLocal: false,
      )) {
        for (final addr in iface.addresses) {
          final ip = addr.address;
          if (addr.isLoopback) continue;
          if (ip.startsWith('169.254.')) continue;
          // Skip pure WSL-ish ranges on phone; keep campus 10.x / 192.168 / 172.16-31
          ips.add(ip);
        }
      }
    } catch (_) {}
    return ips;
  }

  Future<List<InternetAddress>> _subnetBroadcasts() async {
    final out = <InternetAddress>[];
    for (final ip in await _localIpv4s()) {
      final parts = ip.split('.');
      if (parts.length != 4) continue;
      try {
        out.add(InternetAddress('${parts[0]}.${parts[1]}.${parts[2]}.255'));
      } catch (_) {}
    }
    return out;
  }

  /// Parses `VISIONNAV_READY http://host:port` beacon text.
  static String? parseBeacon(String text) {
    const prefix = 'VISIONNAV_READY ';
    if (!text.startsWith(prefix)) return null;
    return normalizeBase(text.substring(prefix.length).trim());
  }

  /// Normalizes a host or URL into `http://host:port`.
  static String? normalizeBase(String raw) {
    var value = raw.trim();
    if (value.isEmpty) return null;
    if (!value.contains('://')) value = 'http://$value';
    final uri = Uri.tryParse(value);
    if (uri == null || uri.host.isEmpty) return null;
    final port = uri.hasPort ? uri.port : 8000;
    return 'http://${uri.host}:$port';
  }

  void close() => _client.close();
}
