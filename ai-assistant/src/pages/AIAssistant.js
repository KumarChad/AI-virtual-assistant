import axios from "axios";
import React, { useEffect, useRef, useState } from "react";
import { io } from "socket.io-client";
import { useNavigate } from 'react-router-dom';


const AIAssistant = () => {
  const [isConnected, setIsConnected] = useState(false);
  const [isRecording, setIsRecording] = useState(false);
  const [inputText, setInputText] = useState("");
  const [airesponse, setAiResponse] = useState("");
  const [transcription, setTranscription] = useState("");
  const [message, setMessage] = useState("");
  const socketRef = useRef(null);
  const peerRef = useRef(null);
  const localStreamRef = useRef(null);
  const remoteAudioRef = useRef(null);
  const mediaRecorderRef = useRef(null);
  const recordedChunksRef = useRef([]);

  const navigate = useNavigate();

  useEffect(() => {
    axios
      .get("http://localhost:8000/protected", { withCredentials: true })
      .then((response) => setMessage(response.data.message))
      .catch(() => {
        navigate("/login");
      });

    socketRef.current = io("http://localhost:8000", {
      transports: ["websocket", "polling"],
    });

    socketRef.current.on("connect", () => {
      console.log("Connected to backend via Socket.IO");
      setIsConnected(true);
    });

    socketRef.current.on("disconnect", () => {
      console.log("Disconnected from backend");
      setIsConnected(false);
    });

    // Log any errors
    socketRef.current.on("connect_error", (err) => {
      console.error("Socket.IO connection error:", err);
    });

    navigator.mediaDevices
    .getUserMedia({ audio: true, video: false })
    .then((stream) => {
        localStreamRef.current = stream
      })
    .catch((err) => {
        console.error("error accessing audio devices: ", err)
      });

    socketRef.current.on("offer", async (offer) => {
      const peer = createPeer();
      peer.setRemoteDescription(new RTCSessionDescription(offer));

      const answer = await peer.createAnswer();
      await peer.setLocalDescription(answer);

      socketRef.current.emit("answer", peer.localDescription);
    });

    socketRef.current.on("answer", (answer) => {
      peerRef.current.setRemoteDescription(new RTCSessionDescription(answer));
    });

    socketRef.current.on("ice-candidate", (candidate) => {
      peerRef.current.addIceCandidate(new RTCIceCandidate(candidate));
    });

    return () => {
      if (socketRef.current) {
        socketRef.current.disconnect();
      }
      if (localStreamRef.current) {
        localStreamRef.current.getTracks().forEach((track) => track.stop());
      }
    };
  }, []);

  const startRecording = () => {
    if(!localStreamRef.current) {
      console.error("No audio stream available");
      return;
    }

    const mediaRecorder = new MediaRecorder(localStreamRef.current);
    mediaRecorderRef.current = mediaRecorder;
    recordedChunksRef.current = [];

    mediaRecorder.ondataavailable = (event) => {
      if(event.data.size > 0) {
        recordedChunksRef.current.push(event.data);
      }
    };

    mediaRecorder.onstop = async () => {
      const audioBlob = new Blob(recordedChunksRef.current, {type: "audio/webm"});
      const formData = new FormData();
      formData.append("file", audioBlob, "recording.webm");

      try {
        const res = await fetch("http://localhost:8000/transcribe/", {
          method: "POST",
          body: formData,
        });
        const Tdata = await res.json();
        console.log("transcription resp: ", Tdata);
        
        const qa_text = Tdata.transcription;
        setTranscription(qa_text)

        if(qa_text) {
          const qares = await fetch("http://localhost:8000/qa/", {
            method: "POST",
            headers: {
              "Content-type": "application/json",
            },
            credentials: "include",
            body: JSON.stringify({question: qa_text}),
          });

          const qaData = await qares.json();
          console.log("QA response:", qaData);
          setAiResponse(qaData.answer);
        }
      }
      catch(err) {
        console.error("error sending audio to backend");
      }
    };

    mediaRecorder.start();
    setIsRecording(true);
  };

  const stopRecording = () => {
    
    if(mediaRecorderRef.current) {
      mediaRecorderRef.current.stop();
      setIsRecording(false);
    }
  };

  const createPeer = () => {
    const peer = new RTCPeerConnection();

    localStreamRef.current
    .getTracks()
    .forEach((track) => peer.addTrack(track, localStreamRef.current));

    peer.ontrack = (event) => {
      remoteAudioRef.current.srcObject = event.streams[0];
    };

    peer.oneicecandidate = (event) => {
      if(event.candidate) {
        socketRef.current.emit("ice-candidate", event.candidate);
      }
    }

    peerRef.current = peer;
    return peer;
  };

  const connectToPeer = async () => {
    const peer = createPeer();

    const offer = await peer.createOffer();
    await peer.setLocalDescription(offer);

    socketRef.current.emit("offer", peer.localDescription);
    setIsConnected(true);
  };

  const sendtobackend = async () => {
    console.log("sending to backend");
    try {
      const res = await fetch("http://localhost:8000/qa/", {
        method: "POST",
        headers: {
          "Content-type": "application/json",
        },
        credentials: "include",
        body: JSON.stringify({ question: inputText }),
      });

      const data = await res.json();
      console.log("backend respinse: ",data.answer);
      setAiResponse(data.answer)
    } catch (err) {
      console.error("error comms with backend: ", err);
    }
  };

  return (
    <div>
      <div><button onClick={() => navigate("/alarms")}>alarms</button></div>
      <h1>Audio chat with AI</h1>
      <br></br>
      <button onClick={connectToPeer} disabled={isConnected}>{isConnected ? "Connected" : "Start chat"}</button>
      <button onClick={isRecording ? stopRecording : startRecording}>
        {isRecording ? "Stop Recording" : "Start Recording"}
      </button>
      <input type="text" placeholder="Ask the assistant..." value={inputText} onChange={(e) => setInputText(e.target.value)} />
      <button onClick={sendtobackend}>Send</button>
      {transcription && (
        <div>
          <h2>Transcription:</h2>
          <p>{transcription}</p>
        </div>
      )}
      {airesponse && (
        <div>
          <h2>response: </h2>
          <p dangerouslySetInnerHTML={{ __html: airesponse.replace(/\n/g, "<br>") }} />
        </div>
      )}
      <audio ref={remoteAudioRef} autoPlay />
    </div>
  );
};

export default AIAssistant;
