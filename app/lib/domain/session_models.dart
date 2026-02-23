enum SessionStatus { uploaded, processing, ready, failed }

SessionStatus sessionStatusFromString(String value) {
  return SessionStatus.values.firstWhere(
    (status) => status.name == value,
    orElse: () => SessionStatus.processing,
  );
}

class SessionListItem {
  SessionListItem({
    required this.id,
    required this.status,
    required this.createdAt,
    this.durationSec,
    this.title,
  });

  final int id;
  final SessionStatus status;
  final DateTime createdAt;
  final int? durationSec;
  final String? title;

  factory SessionListItem.fromJson(Map<String, dynamic> json) {
    return SessionListItem(
      id: json['id'] as int,
      status: sessionStatusFromString(json['status'] as String),
      createdAt: DateTime.parse(json['createdAt'] as String),
      durationSec: json['durationSec'] as int?,
      title: json['title'] as String?,
    );
  }
}

class TranscriptSegment {
  TranscriptSegment({
    required this.start,
    required this.end,
    required this.text,
    this.speaker,
    this.speakerLabel,
    this.speakerName,
    this.sessionSpeakerId,
  });

  final double start;
  final double end;
  final String text;
  final String? speaker;
  final String? speakerLabel;
  final String? speakerName;
  final int? sessionSpeakerId;

  factory TranscriptSegment.fromJson(Map<String, dynamic> json) {
    return TranscriptSegment(
      start: (json['start'] as num).toDouble(),
      end: (json['end'] as num).toDouble(),
      text: json['text'] as String,
      speaker: json['speaker'] as String?,
      speakerLabel: json['speakerLabel'] as String?,
      speakerName: json['speakerName'] as String?,
      sessionSpeakerId: json['sessionSpeakerId'] as int?,
    );
  }
}

class SessionTranscript {
  SessionTranscript({required this.text, required this.segments});

  final String text;
  final List<TranscriptSegment> segments;

  factory SessionTranscript.fromJson(Map<String, dynamic> json) {
    final segmentsJson = json['segments'] as List<dynamic>? ?? <dynamic>[];
    return SessionTranscript(
      text: json['text'] as String,
      segments:
          segmentsJson.map((segment) => TranscriptSegment.fromJson(segment as Map<String, dynamic>)).toList(),
    );
  }
}

class SessionSummary {
  SessionSummary({
    required this.summary,
    required this.actionItems,
    required this.timeline,
    required this.decisions,
  });

  final String summary;
  final List<String> actionItems;
  final List<String> timeline;
  final List<String> decisions;

  factory SessionSummary.fromJson(Map<String, dynamic> json) {
    return SessionSummary(
      summary: json['summary'] as String,
      actionItems: (json['actionItems'] as List<dynamic>? ?? []).cast<String>(),
      timeline: (json['timeline'] as List<dynamic>? ?? []).cast<String>(),
      decisions: (json['decisions'] as List<dynamic>? ?? []).cast<String>(),
    );
  }
}

class SessionMeta {
  SessionMeta({
    required this.id,
    required this.status,
    required this.createdAt,
    this.durationSec,
    this.title,
  });

  final int id;
  final SessionStatus status;
  final DateTime createdAt;
  final int? durationSec;
  final String? title;

  factory SessionMeta.fromJson(Map<String, dynamic> json) {
    return SessionMeta(
      id: json['id'] as int,
      status: sessionStatusFromString(json['status'] as String),
      createdAt: DateTime.parse(json['createdAt'] as String),
      durationSec: json['durationSec'] as int?,
      title: json['title'] as String?,
    );
  }
}

class SessionDetail {
  SessionDetail({required this.meta, this.summary, this.transcript, this.speakers = const []});

  final SessionMeta meta;
  final SessionSummary? summary;
  final SessionTranscript? transcript;
  final List<SessionSpeaker> speakers;

  factory SessionDetail.fromJson(Map<String, dynamic> json) {
    final speakersJson = json['speakers'] as List<dynamic>? ?? <dynamic>[];
    return SessionDetail(
      meta: SessionMeta.fromJson(json['meta'] as Map<String, dynamic>),
      summary:
          json['summary'] != null ? SessionSummary.fromJson(json['summary'] as Map<String, dynamic>) : null,
      transcript: json['transcript'] != null
          ? SessionTranscript.fromJson(json['transcript'] as Map<String, dynamic>)
          : null,
      speakers: speakersJson.map((item) => SessionSpeaker.fromJson(item as Map<String, dynamic>)).toList(),
    );
  }
}

class SessionSpeaker {
  SessionSpeaker({
    required this.id,
    required this.label,
    required this.totalSpeechSec,
    required this.segmentsCount,
    this.displayName,
    this.profileId,
    this.profileName,
    this.clipPath,
    this.matchSimilarity,
  });

  final int id;
  final String label;
  final String? displayName;
  final int? profileId;
  final String? profileName;
  final double totalSpeechSec;
  final int segmentsCount;
  final String? clipPath;
  final double? matchSimilarity;

  factory SessionSpeaker.fromJson(Map<String, dynamic> json) {
    return SessionSpeaker(
      id: json['id'] as int,
      label: json['label'] as String,
      displayName: json['displayName'] as String?,
      profileId: json['profileId'] as int?,
      profileName: json['profileName'] as String?,
      totalSpeechSec: (json['totalSpeechSec'] as num?)?.toDouble() ?? 0,
      segmentsCount: (json['segmentsCount'] as num?)?.toInt() ?? 0,
      clipPath: json['clipPath'] as String?,
      matchSimilarity: (json['matchSimilarity'] as num?)?.toDouble(),
    );
  }
}

class ChatMessage {
  ChatMessage({
    required this.role,
    required this.content,
    required this.createdAt,
    this.citations,
    this.isThinking = false,
  });

  final String role;
  final String content;
  final DateTime createdAt;
  final List<ChatCitation>? citations;
  final bool isThinking;
}

class ChatResponse {
  ChatResponse({required this.assistantMessage, required this.citations});

  final String assistantMessage;
  final List<ChatCitation> citations;

  factory ChatResponse.fromJson(Map<String, dynamic> json) {
    final citationsJson = json['citations'] as List<dynamic>? ?? <dynamic>[];
    return ChatResponse(
      assistantMessage: json['assistantMessage'] as String,
      citations: citationsJson.map((item) => ChatCitation.fromJson(item as Map<String, dynamic>)).toList(),
    );
  }
}

class ChatCitation {
  ChatCitation({required this.timestamp, required this.quote});

  final double timestamp;
  final String quote;

  factory ChatCitation.fromJson(Map<String, dynamic> json) {
    return ChatCitation(
      timestamp: (json['timestamp'] as num).toDouble(),
      quote: json['quote'] as String,
    );
  }
}
