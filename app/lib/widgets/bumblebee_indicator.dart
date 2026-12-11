import 'package:flutter/material.dart';

import '../services/voice/voice_session_manager.dart';
import '../theme/lumos_theme.dart';

/// Minimal floating Bumblebee assistant status pill shown when active.
class BumblebeeIndicator extends StatelessWidget {
  final VoiceSessionManager voice;

  const BumblebeeIndicator({super.key, required this.voice});

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: voice,
      builder: (context, _) {
        if (!voice.isActive && voice.errorMessage == null) {
          return const SizedBox.shrink();
        }

        final isError = !voice.isActive && voice.errorMessage != null;
        final accent = isError
            ? LumosTheme.coral
            : voice.state == BumblebeeVoiceState.speaking
                ? LumosTheme.yellow
                : voice.state == BumblebeeVoiceState.listening
                    ? LumosTheme.sky
                    : LumosTheme.lavender;

        return SafeArea(
          child: Align(
            alignment: Alignment.topCenter,
            child: Container(
              margin: const EdgeInsets.fromLTRB(16, 8, 16, 0),
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
              decoration: BoxDecoration(
                color: LumosTheme.navy.withValues(alpha: 0.94),
                borderRadius: BorderRadius.circular(24),
                boxShadow: [
                  BoxShadow(
                    color: accent.withValues(alpha: 0.35),
                    blurRadius: 16,
                    offset: const Offset(0, 6),
                  ),
                ],
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Container(
                    width: 12,
                    height: 12,
                    decoration: BoxDecoration(
                      color: accent,
                      shape: BoxShape.circle,
                    ),
                  ),
                  const SizedBox(width: 10),
                  Flexible(
                    child: Text(
                      isError ? voice.errorMessage! : voice.stateLabel,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        color: Colors.white,
                        fontWeight: FontWeight.w700,
                        fontSize: 13,
                      ),
                    ),
                  ),
                  if (voice.state == BumblebeeVoiceState.listening) ...[
                    const SizedBox(width: 8),
                    GestureDetector(
                      onTap: voice.stopListeningAndSendNow,
                      child: const Icon(Icons.send_rounded, color: Colors.white70, size: 18),
                    ),
                  ],
                  const SizedBox(width: 8),
                  GestureDetector(
                    onTap: voice.cancelSession,
                    child: const Icon(Icons.close_rounded, color: Colors.white70, size: 18),
                  ),
                ],
              ),
            ),
          ),
        );
      },
    );
  }
}
