"""Correlate negotiation tables with the itinerary revisions they commit."""


def rounds(events, itineraries):
    updates = {}
    for event in itineraries:
        if event['type'] == 'ItinerarySet':
            data = event['data']
            updates[data['participant'], data['itinerary_version']] = data['plan']

    conflicts = {}
    for event in events:
        version = event['conflict_version']
        entry = conflicts.setdefault(version, {'conflict_version': version, 'proposals': [],
                                               'rejections': [], 'forfeits': [], 'acks': []})
        kind = event['type']
        if kind == 'NegotiationNotice':
            entry['participants'] = event['participants']
        elif kind == 'NegotiationProposal':
            entry['proposals'].append({
                key: event[key] for key in ('for_participant', 'proposal_version',
                                            'to_accommodate', 'plan_id')
            })
        elif kind == 'NegotiationRejection':
            entry['rejections'].append({
                'rejected_by': event['rejected_by'], 'table': event['table']
            })
        elif kind == 'NegotiationForfeit':
            entry['forfeits'].append(event['table'])
        elif kind == 'NegotiationAck':
            for ack in event['acknowledgments']:
                entry['acks'].append(dict(ack, matched_plan_id=updates.get(
                    (ack['participant'], ack['itinerary_version'])) if ack['updating'] else None))
        elif kind == 'NegotiationConclusion':
            entry.update(resolved=event['resolved'], selected_table=event['table'])
    return sorted(conflicts.values(), key=lambda entry: entry['conflict_version'])
