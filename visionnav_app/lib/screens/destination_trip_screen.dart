import 'dart:async';

import 'package:flutter/material.dart';
import 'package:latlong2/latlong.dart';
import 'package:visionnav_app/services/direct_bus_planner.dart';
import 'package:visionnav_app/services/location_service.dart';
import 'package:visionnav_app/services/navigation/route_models.dart';
import 'package:visionnav_app/services/navigation/route_navigation_service.dart';
import 'package:visionnav_app/services/navigation/transit_gazetteer.dart';
import 'package:visionnav_app/services/voice_commands.dart';

typedef TripWalk = ({
  Place destination,
  DirectBusPlan? busPlan,
  TransitItinerary? itinerary,
});

class DestinationTripScreen extends StatefulWidget {
  const DestinationTripScreen({
    super.key,
    this.now = DateTime.now,
    this.locate,
    this.walkingRoute,
  });

  final DateTime Function() now;
  final Future<LatLng> Function()? locate;
  final Future<NavRoute> Function(LatLng origin, Place destination)?
  walkingRoute;

  @override
  State<DestinationTripScreen> createState() => _DestinationTripScreenState();
}

class _DestinationTripScreenState extends State<DestinationTripScreen> {
  final _voice = VoiceCommands.shared;
  final _destination = TextEditingController();
  bool _busy = false;
  String? _message;
  DirectBusPlanner? _planner;
  DirectBusPlan? _boardingPlan;
  TransitItinerary? _itinerary;
  bool _canRefreshWait = false;
  /// After a trip offer, voice accepts only yes/no (never a new destination).
  bool _awaitingYesNo = false;
  int _yesNoListenAttempts = 0;

  @override
  void initState() {
    super.initState();
    _voice.register(this, _handleVoice);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && _voice.enabled) {
        unawaited(
          _voice.say('Where would you like to go? Say your destination.'),
        );
      }
    });
  }

  @override
  void dispose() {
    _voice.unregister(this);
    _destination.dispose();
    super.dispose();
  }

  Future<bool> _handleVoice(String words) async {
    if (!mounted || ModalRoute.of(context)?.isCurrent != true) return false;
    final command = normalizeCommand(words);
    if (command == 'screen commands') {
      await _voice.say(
        'Say your destination, or after a trip offer say yes or no.',
      );
      return true;
    }
    // Strict yes/no mode after a trip offer — never write speech into Destination.
    if (_awaitingYesNo || _boardingPlan != null) {
      if (isAffirmativeCommand(command)) {
        // Same action as tapping "Yes, walk to mapped stop".
        _startBoardingWalk();
        return true;
      }
      if (isNegativeCommand(command)) {
        // Spoken no closes the planner (returns to home without navigation).
        await _declineAndClose();
        return true;
      }
      await _voice.say('Please say yes or no only.');
      unawaited(_awaitSpokenYesNo());
      return true;
    }
    if (isGlobalVoiceCommand(command)) return false;
    if (isAffirmativeCommand(command) || isNegativeCommand(command)) {
      await _voice.say(
        'There is no verified bus itinerary to confirm. Say your destination.',
      );
      return true;
    }
    if (command == 'check wait' && _canRefreshWait) {
      await _plan(_destination.text);
      return true;
    }
    final destination = words.replaceFirst(
      RegExp(
        r'^(?:i want to go to|take me to|go to|destination)\s+',
        caseSensitive: false,
      ),
      '',
    );
    await _plan(destination);
    return true;
  }

  Future<void> _plan(String destination) async {
    if (_busy || destination.trim().isEmpty) return;
    // Never treat a yes/no confirmation as a place name.
    final spoken = normalizeCommand(destination);
    if (isAffirmativeCommand(spoken) || isNegativeCommand(spoken)) {
      if (_boardingPlan != null || _awaitingYesNo) {
        if (isAffirmativeCommand(spoken)) {
          _startBoardingWalk();
        } else {
          await _declineAndClose();
        }
      }
      return;
    }
    FocusScope.of(context).unfocus();
    _destination.text = destination.trim();
    setState(() {
      _busy = true;
      _message = null;
      _boardingPlan = null;
      _itinerary = null;
      _canRefreshWait = false;
      _awaitingYesNo = false;
    });
    String message;
    DirectBusPlan? boardingPlan;
    TransitItinerary? itinerary;
    var canRefreshWait = false;
    try {
      final planner = _planner ??= await DirectBusPlanner.load();
      if (!mounted) return;
      if (!planner.serves(destination)) {
        message = planner.listsStop(destination)
            ? 'CDA lists $destination, but this app does not have a usable mapped route for that stop yet.'
            : 'I could not match $destination to a mapped stop on the ${planner.routeCount} supported CDA routes. Say a bus stop name, such as Karachi Company or Faizabad.';
      } else {
        final origin = await (widget.locate ?? _currentLocation)().timeout(
          const Duration(seconds: 15),
        );
        final now = widget.now();
        final options = planner.journeys(
          destination,
          origin,
          now: now,
          includeTransfers: true,
        );
        if (options.isEmpty) {
          message = planner.hasMappedRide(destination, origin)
              ? 'Published CDA service toward $destination has ended for today. Mapped routes usually run from about 6 AM to 10 PM. Try again during those hours.'
              : 'I cannot verify a complete bus itinerary to $destination. The mapped route directions and published schedules do not establish a service that reaches it now, or a timed transfer at a shared stop.';
        } else {
          final selection = await _selectItinerary(
            planner,
            options,
            origin,
            destination,
            now,
          );
          if (selection == null) {
            message =
                'I cannot verify a bus itinerary that is operating after the walk to any mapped boarding stop. Check the destination or try again during published service hours.';
          } else {
            itinerary = selection.itinerary;
            boardingPlan = itinerary.firstLeg;
            message = _itineraryOffer(
              itinerary,
              now,
              walkingDuration: selection.walkingDuration,
              routeDistanceVerified: selection.routeDistanceVerified,
              nearestStopVerified: selection.nearestStopVerified,
            );
            canRefreshWait = true;
          }
        }
      }
    } on LocationUnavailableException catch (error) {
      message = error.message;
    } on TimeoutException {
      message = 'Could not get your location. Check GPS and try again.';
    } on Exception catch (error) {
      message = 'Could not plan this trip: $error';
    }
    if (!mounted) return;
    setState(() {
      _busy = false;
      _message = message;
      _boardingPlan = boardingPlan;
      _itinerary = itinerary;
      _canRefreshWait = canRefreshWait;
      _awaitingYesNo = boardingPlan != null;
      _yesNoListenAttempts = 0;
    });
    await _voice.say(message);
    // Dedicated 15s yes/no listen (same actions as the on-screen buttons).
    // Scheduled after this voice handler returns so VoiceCommands is not busy.
    if (boardingPlan != null && mounted) {
      unawaited(_awaitSpokenYesNo());
    }
  }

  Future<void> _awaitSpokenYesNo() async {
    // Let the outer voice handler clear its busy flag first.
    await Future<void>.delayed(const Duration(milliseconds: 120));
    if (!mounted || !_awaitingYesNo || _boardingPlan == null) return;
    _yesNoListenAttempts++;
    final answer = await _voice.listenForYesNo(
      timeout: const Duration(seconds: 15),
    );
    if (!mounted || !_awaitingYesNo || _boardingPlan == null) return;
    if (answer == true) {
      _startBoardingWalk();
    } else if (answer == false) {
      await _declineAndClose();
    } else if (_yesNoListenAttempts < 2) {
      await _voice.say('Please say yes to start walking, or no to close.');
      if (mounted && _awaitingYesNo && _boardingPlan != null) {
        unawaited(_awaitSpokenYesNo());
      }
    }
  }

  Future<LatLng> _currentLocation() async {
    final gps = await GeolocatorLocationService().getCurrentLocation();
    return LatLng(gps['latitude']!, gps['longitude']!);
  }

  /// Stops within this range need no walking-route API call.
  static const _alreadyAtStopM = 75.0;

  /// Do not consider a farther boarding stop when a nearer valid one exists
  /// within this margin (prevents Shaheen Chowk winning over G-10).
  static const _nearerStopSlackM = 750.0;

  Future<
    ({
      TransitItinerary itinerary,
      Duration? walkingDuration,
      bool routeDistanceVerified,
      bool nearestStopVerified,
    })?
  >
  _selectItinerary(
    DirectBusPlanner planner,
    List<TransitItinerary> options,
    LatLng origin,
    String destination,
    DateTime now,
  ) async {
    final boardingStops = <String, TransitStop>{};
    for (final option in options) {
      boardingStops[option.firstLeg.boarding.key] = option.firstLeg.boarding;
    }
    final orderedStops = boardingStops.values.toList()
      ..sort(
        (a, b) => const Distance()(
          origin,
          a.location,
        ).compareTo(const Distance()(origin, b.location)),
      );
    if (orderedStops.isEmpty) return null;

    final nearestStraightM = const Distance()(
      origin,
      orderedStops.first.location,
    );
    final maxCandidateStraightM = nearestStraightM + _nearerStopSlackM;

    final candidates =
        <
          ({
            TransitItinerary itinerary,
            double distanceM,
            Duration? duration,
            bool routeDistanceVerified,
            double straightLineM,
          })
        >[];
    var sawWalkingRouteFailure = false;
    var attemptedRoutes = 0;

    for (final stop in orderedStops) {
      final straightLineM = const Distance()(origin, stop.location);
      if (straightLineM > maxCandidateStraightM && candidates.isNotEmpty) {
        break;
      }
      if (attemptedRoutes >= 8) break;
      attemptedRoutes++;

      double accessM;
      Duration? walkDuration;
      var routeVerified = false;

      if (straightLineM <= _alreadyAtStopM) {
        accessM = straightLineM;
        walkDuration = Duration.zero;
        routeVerified = true;
      } else {
        try {
          final route = await _walkingRoute(
            origin,
            Place(name: stop.name, location: stop.location),
          ).timeout(const Duration(seconds: 10));
          if (!route.distanceM.isFinite ||
              route.distanceM < 0 ||
              route.distanceM + 25 < straightLineM ||
              !route.durationS.isFinite ||
              route.durationS < 0) {
            sawWalkingRouteFailure = true;
            // Keep the nearer mapped stop with a straight-line estimate instead
            // of discarding it for a far stop whose ORS call happened to work.
            accessM = straightLineM;
            walkDuration = null;
            routeVerified = false;
          } else {
            accessM = route.distanceM;
            walkDuration = Duration(seconds: route.durationS.ceil());
            routeVerified = true;
          }
        } on Exception {
          sawWalkingRouteFailure = true;
          accessM = straightLineM;
          walkDuration = null;
          routeVerified = false;
        }
      }

      // Prefer a departure that is still catchable after the walk. If the walk
      // is long (campus → city) or it is late in the service day, that filter
      // can empty the list even though a published trip still exists — fall
      // back to schedule-from-now so evaluation/demo destinations still offer.
      var timed = planner.journeys(
        destination,
        origin,
        now: now,
        initialWalkDuration: walkDuration ?? Duration.zero,
        initialBoardingKey: stop.key,
        includeTransfers: true,
      );
      var usedWalkForTiming = walkDuration ?? Duration.zero;
      if (timed.isEmpty && usedWalkForTiming > Duration.zero) {
        timed = planner.journeys(
          destination,
          origin,
          now: now,
          initialWalkDuration: Duration.zero,
          initialBoardingKey: stop.key,
          includeTransfers: true,
        );
        usedWalkForTiming = Duration.zero;
      }
      if (timed.isEmpty) continue;

      candidates.add((
        itinerary: timed.first.withFirstLeg(
          timed.first.firstLeg.withAccessDistance(
            distanceM: accessM,
            isWalkingRoute: routeVerified,
          ),
        ),
        distanceM: accessM,
        duration: usedWalkForTiming > Duration.zero ? walkDuration : null,
        routeDistanceVerified: routeVerified,
        straightLineM: straightLineM,
      ));
    }

    // Last resort: keep the already-found itinerary with straight-line access
    // instead of failing the whole plan (ORS/walk-timing edge cases).
    if (candidates.isEmpty) {
      if (options.isEmpty) return null;
      final fallback = options.first;
      final boarding = fallback.firstLeg.boarding;
      final straightLineM = const Distance()(origin, boarding.location);
      return (
        itinerary: fallback.withFirstLeg(
          fallback.firstLeg.withAccessDistance(
            distanceM: straightLineM,
            isWalkingRoute: false,
          ),
        ),
        walkingDuration: null,
        routeDistanceVerified: false,
        nearestStopVerified: false,
      );
    }

    candidates.sort((a, b) {
      final byStraight = a.straightLineM.compareTo(b.straightLineM);
      if (byStraight != 0) return byStraight;
      final byLegs = a.itinerary.legs.length.compareTo(b.itinerary.legs.length);
      if (byLegs != 0) return byLegs;
      final byAccess = a.distanceM.compareTo(b.distanceM);
      if (byAccess != 0) return byAccess;
      return (a.itinerary.firstLeg.scheduledDeparture ?? DateTime.utc(9999))
          .compareTo(
            b.itinerary.firstLeg.scheduledDeparture ?? DateTime.utc(9999),
          );
    });

    final best = candidates.first;
    final nearerExistsUnrouted = candidates.any(
      (c) =>
          c.straightLineM + 25 < best.straightLineM &&
          !c.routeDistanceVerified,
    );
    return (
      itinerary: best.itinerary,
      walkingDuration: best.duration,
      routeDistanceVerified: best.routeDistanceVerified,
      nearestStopVerified: !sawWalkingRouteFailure && !nearerExistsUnrouted,
    );
  }

  Future<NavRoute> _walkingRoute(LatLng origin, Place destination) {
    final route = widget.walkingRoute;
    if (route != null) return route(origin, destination);
    return RouteNavigationService.instance.router.walkingRoute(
      origin,
      destination,
    );
  }

  String _itineraryOffer(
    TransitItinerary itinerary,
    DateTime now, {
    required Duration? walkingDuration,
    required bool routeDistanceVerified,
    required bool nearestStopVerified,
  }) {
    final first = itinerary.firstLeg;
    final access = first.boardingDistanceM;
    final beyondGuideline = access > DirectBusPlan.maximumBoardingWalkM;
    final distanceText = access >= 1000
        ? '${(access / 1000).toStringAsFixed(access >= 10000 ? 0 : 1)} kilometres'
        : '${access.round()} metres';
    final distanceKind = routeDistanceVerified ? 'Walk' : 'About';
    final next = first.nextDeparture(
      now,
      timeToBoard: walkingDuration ?? Duration.zero,
    );
    final waitPart = next == null
        ? first.terminalsOnly && first.departures.isEmpty
              ? 'No fixed timetable.'
              : 'No more published buses today.'
        : () {
            final ready = now.add(walkingDuration ?? Duration.zero);
            final minutes = (next.difference(ready).inSeconds / 60)
                .ceil()
                .clamp(0, 24 * 60);
            return 'Next bus ${_formatLocalTime(next)}, about $minutes minutes.';
          }();
    final transferPart = [
      for (var i = 1; i < itinerary.legs.length; i++)
        'Transfer to ${itinerary.legs[i].route} toward ${itinerary.legs[i].toward} at ${itinerary.legs[i].boarding.name}'
            '${itinerary.legs[i].scheduledDeparture == null ? '' : ', ${_formatLocalTime(itinerary.legs[i].scheduledDeparture!)}'}.',
    ].join(' ');
    final extras = <String>[
      if (first.terminalsOnly) 'Terminals only.',
      if (beyondGuideline) 'More than 2 kilometres.',
    ].join(' ');
    return 'Take ${first.route} toward ${first.toward}. '
        'Board at ${first.boarding.name}. '
        'Get off at ${first.exit.name}. '
        '$distanceKind $distanceText. '
        '$waitPart '
        '${transferPart.isEmpty ? '' : '$transferPart '}'
        '${extras.isEmpty ? '' : '$extras '}'
        'Say yes for walking directions, or no.';
  }

  String _formatLocalTime(DateTime time) {
    final clock = time.toUtc().add(const Duration(hours: 5));
    final hour = clock.hour % 12 == 0 ? 12 : clock.hour % 12;
    final minute = clock.minute.toString().padLeft(2, '0');
    final period = clock.hour < 12 ? 'AM' : 'PM';
    return '$hour:$minute $period Islamabad time';
  }

  void _startBoardingWalk() {
    final plan = _boardingPlan;
    if (_busy || plan == null) return;
    _awaitingYesNo = false;
    // Same result as the "Yes, walk to mapped stop" button — starts walking
    // navigation with turn guidance, detection, and depth on the camera tab.
    Navigator.of(context).pop<TripWalk>((
      destination: Place(
        name: plan.boarding.name,
        location: plan.boardingWalkLocation,
        displayName: plan.boardingCurbLocation == null
            ? null
            : 'Estimated boarding kerb for ${plan.route} toward ${plan.toward}',
      ),
      busPlan: plan,
      itinerary: _itinerary,
    ));
  }

  Future<void> _declineBoardingWalk() async {
    _awaitingYesNo = false;
    setState(() {
      _boardingPlan = null;
      _itinerary = null;
      _canRefreshWait = false;
      _message = 'Trip cancelled. You will not be guided to the stop.';
    });
    await _voice.say('Trip cancelled. You will not be guided to the stop.');
  }

  /// Spoken "no": cancel the offer and close the trip planner screen.
  Future<void> _declineAndClose() async {
    _awaitingYesNo = false;
    setState(() {
      _boardingPlan = null;
      _itinerary = null;
      _canRefreshWait = false;
      _message = 'Trip cancelled.';
    });
    await _voice.say('Trip cancelled.');
    if (mounted) Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Plan a bus trip'),
      actions: [
        IconButton(
          tooltip: 'Resume voice commands',
          icon: const Icon(Icons.mic),
          onPressed: () => _voice.start(),
        ),
      ],
    ),
    body: ListView(
      padding: const EdgeInsets.all(24),
      children: [
        Text(
          'Where would you like to go?',
          style: Theme.of(context).textTheme.titleLarge,
        ),
        const SizedBox(height: 12),
        const Text(
          'Say or type a bus stop name, such as Karachi Company or Faizabad.',
        ),
        const SizedBox(height: 16),
        TextField(
          controller: _destination,
          enabled: !_busy,
          decoration: const InputDecoration(labelText: 'Destination'),
          textInputAction: TextInputAction.search,
          onSubmitted: _plan,
          onChanged: (_) {
            // Do not clear a live yes/no offer when speech accidentally updates text.
            if (_message == null || _awaitingYesNo) return;
            setState(() {
              _message = null;
              _boardingPlan = null;
              _itinerary = null;
              _canRefreshWait = false;
            });
          },
        ),
        const SizedBox(height: 16),
        FilledButton(
          onPressed: _busy ? null : () => _plan(_destination.text),
          child: Text(_busy ? 'Finding your trip' : 'Find a bus trip'),
        ),
        if (_message case final message?) ...[
          const SizedBox(height: 16),
          Semantics(liveRegion: true, child: Text(message)),
        ],
        if (_canRefreshWait && !_busy) ...[
          if (_boardingPlan != null) ...[
            FilledButton(
              onPressed: _startBoardingWalk,
              child: const Text('Yes, walk to mapped stop'),
            ),
            TextButton(
              onPressed: _declineBoardingWalk,
              child: const Text('No, cancel trip'),
            ),
          ],
          TextButton(
            onPressed: () => _plan(_destination.text),
            child: const Text('Check scheduled wait again'),
          ),
        ],
      ],
    ),
  );
}
