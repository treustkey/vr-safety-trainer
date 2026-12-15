using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

[Serializable] public class TrainingEvent {
    public string event_id;
    public string action;
    public float t_s;
}

[Serializable] public class TrainingSession {
    public string session_id;
    public string learner_id;
    public string scenario_id;
    public List<TrainingEvent> events = new List<TrainingEvent>();
}

public class SessionRecorder : MonoBehaviour {
    private TrainingSession session;
    private float started;
    private string savedPath = "";
    private string learner = "synthetic-001";
    private string scenario = "training-01-v1";
    private readonly Dictionary<Collider, string> stations = new Dictionary<Collider, string>();
    private static readonly string[] Actions = { "recognize_alarm", "notify_instructor", "leave_zone" };
    private static readonly string[] Labels = { "Alarm panel", "Radio post", "Exit zone" };

    void Start() {
        var camera = Camera.main;
        if (camera != null) {
            camera.transform.position = new Vector3(0, 4, -7);
            camera.transform.LookAt(new Vector3(0, 0.5f, 0));
        }
        for (int i = 0; i < Actions.Length; i++) {
            var station = GameObject.CreatePrimitive(PrimitiveType.Cube);
            station.name = Labels[i];
            station.transform.position = new Vector3((i - 1) * 2.8f, 0.65f, 0);
            station.transform.localScale = new Vector3(1.3f, 1.3f, 1.3f);
            station.GetComponent<Renderer>().material.color = new[] {
                new Color(0.85f, 0.25f, 0.21f), new Color(0.18f, 0.52f, 0.85f),
                new Color(0.16f, 0.67f, 0.46f)
            }[i];
            stations.Add(station.GetComponent<Collider>(), Actions[i]);
        }
    }

    public void ResetSession() {
        if (string.IsNullOrWhiteSpace(learner) || string.IsNullOrWhiteSpace(scenario)) {
            savedPath = "Enter both identifiers.";
            return;
        }
        session = new TrainingSession {
            session_id = Guid.NewGuid().ToString(), learner_id = learner.Trim(), scenario_id = scenario.Trim()
        };
        started = Time.realtimeSinceStartup;
        savedPath = "";
    }

    public void RecordAction(string action) {
        if (session == null) return;
        session.events.Add(new TrainingEvent {
            event_id = Guid.NewGuid().ToString(), action = action,
            t_s = Time.realtimeSinceStartup - started
        });
    }

    public void SaveSession() {
        if (session == null) return;
        var path = Path.Combine(Application.persistentDataPath, session.session_id + ".json");
        try {
            File.WriteAllText(path, JsonUtility.ToJson(session, true));
            savedPath = path;
            session = null;
            Debug.Log("Session saved: " + savedPath);
        } catch (IOException error) {
            savedPath = error.Message;
        } catch (UnauthorizedAccessException error) {
            savedPath = error.Message;
        }
    }

    void OnGUI() {
        var panel = new Rect(12, 12, Mathf.Min(310, Screen.width / 3f), 380);
        var mouse = Event.current;
        if (session != null && Camera.main != null && mouse.type == EventType.MouseDown &&
                mouse.button == 0 && !panel.Contains(mouse.mousePosition)) {
            var point = new Vector3(mouse.mousePosition.x, Screen.height - mouse.mousePosition.y);
            if (Physics.Raycast(Camera.main.ScreenPointToRay(point), out var hit) &&
                    stations.TryGetValue(hit.collider, out var action)) {
                RecordAction(action);
                mouse.Use();
            }
        }
        GUILayout.BeginArea(panel, GUI.skin.box);
        GUILayout.Label("Training exercise");
        GUILayout.Label("Learner ID");
        GUI.enabled = session == null;
        learner = GUILayout.TextField(learner);
        GUILayout.Label("Scenario ID");
        scenario = GUILayout.TextField(scenario);
        if (GUILayout.Button("Start session")) ResetSession();
        GUI.enabled = session != null;
        GUILayout.Label("Click a station in the scene or choose it below.");
        for (int i = 0; i < Actions.Length; i++) {
            if (GUILayout.Button(Labels[i])) RecordAction(Actions[i]);
        }
        if (GUILayout.Button("Finish and save JSON")) SaveSession();
        GUI.enabled = true;
        GUILayout.Label("Events: " + (session == null ? 0 : session.events.Count));
        GUILayout.Label(savedPath);
        GUILayout.EndArea();
    }
}