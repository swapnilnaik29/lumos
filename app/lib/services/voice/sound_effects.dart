import 'dart:math' as math;
import 'dart:typed_data';

/// Synthesizes lightweight in-memory WAV chimes, timer beeps & phone alarm tones.
class SoundEffects {
  static Uint8List? _chimeCache;
  static Uint8List? _alarmCache;
  static Uint8List? _timerBeepCache;

  static Uint8List _buildWav(List<int> pcm16Samples, int sampleRate) {
    final dataLen = pcm16Samples.length * 2;
    final byteData = ByteData(44 + dataLen);

    // RIFF header
    byteData.setUint8(0, 0x52); // R
    byteData.setUint8(1, 0x49); // I
    byteData.setUint8(2, 0x46); // F
    byteData.setUint8(3, 0x46); // F
    byteData.setUint32(4, 36 + dataLen, Endian.little);
    byteData.setUint8(8, 0x57); // W
    byteData.setUint8(9, 0x41); // A
    byteData.setUint8(10, 0x56); // V
    byteData.setUint8(11, 0x45); // E

    // fmt chunk
    byteData.setUint8(12, 0x66); // f
    byteData.setUint8(13, 0x6D); // m
    byteData.setUint8(14, 0x74); // t
    byteData.setUint8(15, 0x20); // space
    byteData.setUint32(16, 16, Endian.little);
    byteData.setUint16(20, 1, Endian.little);
    byteData.setUint16(22, 1, Endian.little);
    byteData.setUint32(24, sampleRate, Endian.little);
    byteData.setUint32(28, sampleRate * 2, Endian.little);
    byteData.setUint16(32, 2, Endian.little);
    byteData.setUint16(34, 16, Endian.little);

    // data chunk
    byteData.setUint8(36, 0x64); // d
    byteData.setUint8(37, 0x61); // a
    byteData.setUint8(38, 0x74); // t
    byteData.setUint8(39, 0x61); // a
    byteData.setUint32(40, dataLen, Endian.little);

    for (var i = 0; i < pcm16Samples.length; i++) {
      byteData.setInt16(44 + i * 2, pcm16Samples[i].clamp(-32767, 32767), Endian.little);
    }
    return byteData.buffer.asUint8List();
  }

  /// Pleasant 2-note Bumblebee wake chime (~180 ms).
  static Uint8List chimeWav() {
    if (_chimeCache != null) return _chimeCache!;
    const sr = 16000;
    final noteSamples = (sr * 0.09).round();
    final samples = <int>[];
    final freqs = [587.33, 880.0]; // D5 -> A5
    for (final f in freqs) {
      for (var i = 0; i < noteSamples; i++) {
        final t = i / sr;
        final env = math.sin(math.pi * (i / noteSamples));
        final val = (math.sin(2 * math.pi * f * t) * 14000 * env).round();
        samples.add(val);
      }
    }
    _chimeCache = _buildWav(samples, sr);
    return _chimeCache!;
  }

  /// Classic 4-pulse phone alarm ringtone (1.6s loopable).
  static Uint8List alarmToneWav() {
    if (_alarmCache != null) return _alarmCache!;
    const sr = 16000;
    final total = (sr * 1.6).round();
    final samples = List<int>.filled(total, 0);
    for (var i = 0; i < total; i++) {
      final sec = i / sr;
      final inPulse = (sec >= 0.00 && sec < 0.14) ||
          (sec >= 0.20 && sec < 0.34) ||
          (sec >= 0.40 && sec < 0.54) ||
          (sec >= 0.60 && sec < 0.74);
      if (inPulse) {
        final f1 = math.sin(2 * math.pi * 987.77 * sec); // B5
        final f2 = math.sin(2 * math.pi * 1318.51 * sec); // E6
        samples[i] = ((f1 * 0.6 + f2 * 0.4) * 24000).round();
      }
    }
    _alarmCache = _buildWav(samples, sr);
    return _alarmCache!;
  }

  /// Crisp 3-beep timer-finished tone (~1.0s).
  static Uint8List timerDoneBeepWav() {
    if (_timerBeepCache != null) return _timerBeepCache!;
    const sr = 16000;
    final total = (sr * 1.05).round();
    final samples = List<int>.filled(total, 0);
    for (var i = 0; i < total; i++) {
      final sec = i / sr;
      final inBeep = (sec < 0.16) ||
          (sec >= 0.26 && sec < 0.42) ||
          (sec >= 0.52 && sec < 0.78);
      if (inBeep) {
        samples[i] = (math.sin(2 * math.pi * 1046.5 * sec) * 22000).round(); // C6
      }
    }
    _timerBeepCache = _buildWav(samples, sr);
    return _timerBeepCache!;
  }
}
