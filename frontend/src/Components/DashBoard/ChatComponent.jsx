import React from 'react'
import './ChatComponent.css'
export default function ChatComponent(props) {
    const chats = props.chat || "No interview transcript yet."

    return (
        <div class="chat-box">
            <pre>
                {chats}
            </pre>
        </div>
    )
}
