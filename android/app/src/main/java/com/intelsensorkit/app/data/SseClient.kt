package com.intelsensorkit.app.data

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.sse.EventSource
import okhttp3.sse.EventSourceListener
import okhttp3.sse.EventSources

/** Live updates from `GET /events`. */
class SseClient(
    private val client: OkHttpClient = OkHttpClient(),
) {
    interface Listener {
        fun onOpen()

        fun onSnapshot(kits: List<Kit>)

        fun onUpdate(kit: Kit)

        fun onError(error: Throwable)
    }

    fun open(
        baseUrl: String,
        token: String,
        listener: Listener,
    ): EventSource {
        val url = ServerUrl.normalize(baseUrl) + "/events"
        val builder = Request.Builder().url(url)
        if (token.isNotBlank()) {
            builder.header("Authorization", "Bearer $token")
        }

        return EventSources.createFactory(client).newEventSource(
            builder.build(),
            object : EventSourceListener() {
                override fun onOpen(eventSource: EventSource, response: Response) {
                    listener.onOpen()
                }

                override fun onEvent(
                    eventSource: EventSource,
                    id: String?,
                    type: String?,
                    data: String,
                ) {
                    try {
                        when (type) {
                            "snapshot" -> listener.onSnapshot(KitJson.parseKits(data))
                            "update" -> listener.onUpdate(KitJson.parseKit(data))
                        }
                    } catch (error: Throwable) {
                        listener.onError(error)
                    }
                }

                override fun onClosed(eventSource: EventSource) {
                    listener.onError(IllegalStateException("event stream closed"))
                }

                override fun onFailure(
                    eventSource: EventSource,
                    t: Throwable?,
                    response: Response?,
                ) {
                    listener.onError(
                        t ?: IllegalStateException(
                            "event stream failed: HTTP ${response?.code}",
                        ),
                    )
                }
            },
        )
    }
}
