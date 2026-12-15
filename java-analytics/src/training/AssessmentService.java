package training;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

final class AssessmentService {
    Assessment evaluate(Scenario scenario, Session session) {
        if (!scenario.id.equals(session.scenarioId)) {
            throw new IllegalArgumentException("Scenario mismatch");
        }

        List<EvaluatedEvent> events = new ArrayList<>();
        Set<String> failed = new HashSet<>();
        int next = 0;
        BigDecimal earned = BigDecimal.ZERO;
        for (Event event : session.events) {
            Integer position = scenario.positionOf(event.action);
            Status status;
            if (position == null) {
                status = Status.unknown;
            } else {
                Step step = scenario.steps.get(position);
                if (position < next) {
                    status = Status.duplicate;
                } else if (position > next) {
                    status = Status.out_of_order;
                } else {
                    next++;
                    status = event.t_s <= step.deadline ? Status.ok : Status.late;
                }
                if (status == Status.ok) {
                    earned = earned.add(step.weight);
                }
                if (step.critical && (status == Status.late || status == Status.out_of_order)) {
                    failed.add(step.action);
                }
            }
            events.add(new EvaluatedEvent(event, status));
        }

        List<String> missing = new ArrayList<>();
        List<String> criticalFailed = new ArrayList<>();
        BigDecimal total = BigDecimal.ZERO;
        for (int i = 0; i < scenario.steps.size(); i++) {
            Step step = scenario.steps.get(i);
            total = total.add(step.weight);
            if (i >= next) {
                missing.add(step.action);
            }
            if (step.critical && (i >= next || failed.contains(step.action))) {
                criticalFailed.add(step.action);
            }
        }
        BigDecimal scaled = earned.multiply(BigDecimal.valueOf(100));
        boolean passed = scaled.compareTo(scenario.passScore.multiply(total)) >= 0
            && criticalFailed.isEmpty();
        double rounded = scaled.divide(total, 2, RoundingMode.HALF_EVEN).doubleValue();
        return new Assessment(session, rounded, passed, missing, criticalFailed, events);
    }
}