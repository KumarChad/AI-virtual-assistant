import axios from "axios";
import React, { useEffect, useRef, useState } from "react";
import { io } from "socket.io-client";
import { useNavigate } from "react-router-dom";

import { API_BASE_URL } from "../config";

const REQUEST_TIMEOUT_MS = 15000;

const AIAssistant = () => {
  const [isSocketConnected, setIsSocketConnected] = useState(false);
  const [isPeerConnected, setIsPeerConnected] = useState(false);
  const [isRecording, setIsRecording] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [inputText, setInputText] = useState("");
  const [messages, setMessages] = useState([]);
  const [transcription, setTranscription] = useState("");
  const [statusMessage, setStatusMessage] = useState("");
  const [errorMessage, setErrorMessage] = useState("");
  const socketRef = useRef(null);
  const peerRef = useRef(null);
  const localStreamRef = useRef(null);
  const remoteAudioRef = useRef(null);
  const mediaRecorderRef = useRef(null);
  const recordedChunksRef = useRef([]);

  const navigate = useNavigate();

  const fetchWithTimeout = async (url, options = {}, timeoutMs = REQUEST_TIMEOUT_MS) => {
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timeoutId = controller ? window.setTimeout(() => controller.abort(), timeoutMs) : null;

    try {
      return await fetch(url, {
        ...options,
        signal: controller?.signal,
      });
    } finally {
      if (timeoutId) {
        window.clearTimeout(timeoutId);
      }
    }
  };

  useEffect(() => {
    let isMounted = true;
    const loadChatHistory = async () => {
      try {
        const res = await fetchWithTimeout(`${API_BASE_URL}/chat/history`, {
          credentials: "include",
        });
        const data = await res.json();
        if (!res.ok) {
          throw new Error(data.detail || "Unable to load chat history.");
        }
        if (isMounted) {
          setMessages(data.messages || []);
        }
      } catch (err) {
        if (isMounted) {
          setErrorMessage(
            err.name === "AbortError" ? "Loading chat history timed out." : err.message || "Unable to load chat history."
          );
        }
      }
    };

    axios
      .get(`${API_BASE_URL}/protected`, { withCredentials: true, timeout: REQUEST_TIMEOUT_MS })
      .then((response) => {
        if (isMounted) {
          setStatusMessage(response.data.message);
          loadChatHistory();
        }
      })
      .catch(() => {
        if (isMounted) {
          navigate("/login");
        }
      });

    socketRef.current = io(API_BASE_URL, {
      transports: ["websocket", "polling"],
      withCredentials: true,
    });

    socketRef.current.on("connect", () => {
      setIsSocketConnected(true);
      setErrorMessage("");
    });

    socketRef.current.on("disconnect", () => {
      setIsSocketConnected(false);
      setIsPeerConnected(false);
    });

    socketRef.current.on("connect_error", (err) => {
      setErrorMessage(`Socket connection error: ${err.message}`);
    });

    navigator.mediaDevices
      .getUserMedia({ audio: true, video: false })
      .then((stream) => {
        localStreamRef.current = stream;
      })
      .catch((err) => {
        setErrorMessage(`Unable to access microphone: ${err.message}`);
      });

    socketRef.current.on("offer", async (offer) => {
      const peer = createPeer();
      await peer.setRemoteDescription(new RTCSessionDescription(offer));

      const answer = await peer.createAnswer();
      await peer.setLocalDescription(answer);

      socketRef.current.emit("answer", peer.localDescription);
      setIsPeerConnected(true);
    });

    socketRef.current.on("answer", async (answer) => {
      if (!peerRef.current) {
        return;
      }
      await peerRef.current.setRemoteDescription(new RTCSessionDescription(answer));
      setIsPeerConnected(true);
    });

    socketRef.current.on("ice-candidate", async (candidate) => {
      if (!peerRef.current) {
        return;
      }
      try {
        await peerRef.current.addIceCandidate(new RTCIceCandidate(candidate));
      } catch (err) {
        console.error("error adding ICE candidate", err);
      }
    });

    return () => {
      isMounted = false;
      if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
        mediaRecorderRef.current.stop();
      }
      if (peerRef.current) {
        peerRef.current.close();
      }
      if (socketRef.current) {
        socketRef.current.disconnect();
      }
      if (localStreamRef.current) {
        localStreamRef.current.getTracks().forEach((track) => track.stop());
      }
    };
  }, [navigate]);

  const createPeer = () => {
    if (!localStreamRef.current) {
      throw new Error("No local audio stream available.");
    }

    const peer = new RTCPeerConnection();

    localStreamRef.current.getTracks().forEach((track) => peer.addTrack(track, localStreamRef.current));

    peer.ontrack = (event) => {
      if (remoteAudioRef.current) {
        remoteAudioRef.current.srcObject = event.streams[0];
      }
    };

    peer.onicecandidate = (event) => {
      if (event.candidate && socketRef.current) {
        socketRef.current.emit("ice-candidate", event.candidate);
      }
    };

    peer.onconnectionstatechange = () => {
      if (peer.connectionState === "connected") {
        setIsPeerConnected(true);
      }
      if (["failed", "disconnected", "closed"].includes(peer.connectionState)) {
        setIsPeerConnected(false);
      }
    };

    peerRef.current = peer;
    return peer;
  };

  const connectToPeer = async () => {
    if (!socketRef.current || !isSocketConnected) {
      setErrorMessage("The backend socket is not connected yet.");
      return;
    }

    try {
      const peer = createPeer();
      const offer = await peer.createOffer();
      await peer.setLocalDescription(offer);
      socketRef.current.emit("offer", peer.localDescription);
      setErrorMessage("");
    } catch (err) {
      setErrorMessage(err.message || "Unable to start the audio chat.");
    }
  };

  const appendOptimisticUserMessage = (content) => {
    const tempId = `temp-user-${Date.now()}`;
    setMessages((prevMessages) => [
      ...prevMessages,
      {
        id: tempId,
        role: "user",
        content,
      },
    ]);
  };

  const appendAssistantMessage = (message) => {
    setMessages((prevMessages) => [...prevMessages, message]);
  };

  const sendQuestion = async (question, options = {}) => {
    const trimmedQuestion = question.trim();
    if (!trimmedQuestion) {
      setErrorMessage("Please enter a question before sending.");
      return;
    }

    appendOptimisticUserMessage(trimmedQuestion);
    if (options.clearInput !== false) {
      setInputText("");
    }
    setIsSending(true);

    try {
      const res = await fetchWithTimeout(`${API_BASE_URL}/qa/`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        credentials: "include",
        body: JSON.stringify({ question: trimmedQuestion }),
      });

      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || data.error || "Unable to get a response from the assistant.");
      }

      appendAssistantMessage(
        data.assistant_message || {
          id: `assistant-${Date.now()}`,
          role: "assistant",
          content: data.answer || "",
        }
      );
      const modeStatusMessages = {
        openai: "Chatting via the OpenAI API.",
        local_llm: "Chatting via a locally hosted model.",
        local: "Chatting with the built-in local assistant (no LLM configured).",
      };
      setStatusMessage(modeStatusMessages[data.mode] || "Chatting with the assistant.");
      setErrorMessage("");
    } catch (err) {
      setErrorMessage(err.name === "AbortError" ? "The assistant request timed out. The backend may be busy." : err.message || "Error communicating with the backend.");
    } finally {
      setIsSending(false);
    }
  };

  const clearConversation = async () => {
    try {
      const res = await fetchWithTimeout(`${API_BASE_URL}/chat/history`, {
        method: "DELETE",
        credentials: "include",
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Unable to clear chat history.");
      }
      setMessages([]);
      setStatusMessage(data.message || "Chat history cleared.");
      setErrorMessage("");
    } catch (err) {
      setErrorMessage(err.name === "AbortError" ? "Clearing chat history timed out." : err.message || "Unable to clear chat history.");
    }
  };

  const startRecording = () => {
    if (!localStreamRef.current) {
      setErrorMessage("No audio stream available.");
      return;
    }

    const mediaRecorder = new MediaRecorder(localStreamRef.current);
    mediaRecorderRef.current = mediaRecorder;
    recordedChunksRef.current = [];

    mediaRecorder.ondataavailable = (event) => {
      if (event.data.size > 0) {
        recordedChunksRef.current.push(event.data);
      }
    };

    mediaRecorder.onstop = async () => {
      const audioBlob = new Blob(recordedChunksRef.current, { type: "audio/webm" });
      const formData = new FormData();
      formData.append("file", audioBlob, "recording.webm");

      try {
        const res = await fetchWithTimeout(`${API_BASE_URL}/transcribe/`, {
          method: "POST",
          body: formData,
        }, 25000);

        const data = await res.json();
        if (!res.ok) {
          throw new Error(data.detail || data.error || "Unable to transcribe the recording.");
        }

        const qaText = data.transcription || "";
        setTranscription(qaText);
        if (qaText) {
          await sendQuestion(qaText, { clearInput: false });
        }
      } catch (err) {
        setErrorMessage(
          err.name === "AbortError" ? "Voice transcription timed out. Try text input or a shorter recording." : err.message || "Error sending audio to the backend."
        );
      }
    };

    mediaRecorder.start();
    setIsRecording(true);
    setErrorMessage("");
  };

  const stopRecording = () => {
    if (mediaRecorderRef.current) {
      mediaRecorderRef.current.stop();
      setIsRecording(false);
    }
  };

  const handleKeyDown = async (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      await sendQuestion(inputText);
    }
  };

  return (
    <div>
      <div>
        <button onClick={() => navigate("/alarms")}>alarms</button>
        <button onClick={clearConversation}>clear chat</button>
      </div>
      <h1>Audio chat with AI</h1>
      {statusMessage && <p>{statusMessage}</p>}
      {errorMessage && <p>{errorMessage}</p>}
      <button onClick={connectToPeer} disabled={!isSocketConnected || isPeerConnected}>
        {isPeerConnected ? "Chat connected" : "Start chat"}
      </button>
      <button onClick={isRecording ? stopRecording : startRecording}>
        {isRecording ? "Stop recording" : "Start recording"}
      </button>

      <div>
        <h2>Conversation</h2>
        {messages.length === 0 ? (
          <p>No messages yet. Say hi, ask a question, or tell it to set an alarm.</p>
        ) : (
          messages.map((message) => (
            <div key={message.id}>
              <strong>{message.role === "user" ? "You" : "Assistant"}:</strong> {message.content}
            </div>
          ))
        )}
      </div>

      <textarea
        placeholder="Talk to the assistant..."
        value={inputText}
        onChange={(event) => setInputText(event.target.value)}
        onKeyDown={handleKeyDown}
        rows={3}
      />
      <div>
        <button onClick={() => sendQuestion(inputText)} disabled={isSending}>
          {isSending ? "Sending..." : "Send"}
        </button>
      </div>

      {transcription && (
        <div>
          <h2>Latest transcription</h2>
          <p>{transcription}</p>
        </div>
      )}
      <audio ref={remoteAudioRef} autoPlay />
    </div>
  );
};

export default AIAssistant;
