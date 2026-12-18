package com.h5.companion

import android.app.Application
import com.h5.companion.data.local.AppDatabase
import com.h5.companion.data.local.SecureSessionStore
import com.h5.companion.data.remote.RetrofitClient
import com.h5.companion.data.remote.WebSocketManager
import com.h5.companion.data.repository.CommunicationRepository
import com.h5.companion.data.sync.ConnectivityObserver

class H5PatientApp : Application() {

    lateinit var sessionStore: SecureSessionStore
        private set
    lateinit var database: AppDatabase
        private set
    lateinit var repository: CommunicationRepository
        private set

    override fun onCreate() {
        super.onCreate()
        sessionStore = SecureSessionStore(this)
        database = AppDatabase.getInstance(this)
        val retrofitClient = RetrofitClient(sessionStore)
        val connectivityObserver = ConnectivityObserver(this)
        val wsManager = WebSocketManager(retrofitClient.okHttpClient, sessionStore)

        repository = CommunicationRepository(
            context = this,
            db = database,
            sessionStore = sessionStore,
            retrofitClient = retrofitClient,
            connectivityObserver = connectivityObserver,
            webSocketManager = wsManager
        )
    }
}
