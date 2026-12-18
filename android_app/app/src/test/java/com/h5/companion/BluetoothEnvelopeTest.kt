package com.h5.companion

import com.h5.companion.data.transport.BluetoothTransport
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class BluetoothEnvelopeTest {

    @Test
    fun encryptedRelayPacketDecrementsTtlAndSuppressesDuplicates() {
        val transport = BluetoothTransport(relayHmacKey = "test-relay-key".toByteArray(), maxTtl = 4)
        assertFalse(transport.isAvailable())

        val packet = transport.buildPacket(
            packetId = "pkt-001",
            senderId = "P-100",
            receiverId = "ASHA-096P",
            encryptedPayloadB64 = "ZW5jcnlwdGVkX3BheWxvYWQ=",
            createdTsIso = "2026-12-18T10:00:00Z"
        )

        val (acceptedFirst, forwarded) = transport.acceptForRelay(packet)
        assertTrue(acceptedFirst)
        assertNotNull(forwarded)
        assertEquals(3, forwarded!!.ttl)
        assertEquals(1, forwarded.hopCount)

        // Duplicate suppression
        val (acceptedDuplicate, _) = transport.acceptForRelay(packet)
        assertFalse(acceptedDuplicate)
    }

    @Test
    fun tamperedPacketIsRejected() {
        val transport = BluetoothTransport(relayHmacKey = "test-relay-key".toByteArray())
        val packet = transport.buildPacket(
            packetId = "pkt-002",
            senderId = "P-100",
            receiverId = "ASHA-096P",
            encryptedPayloadB64 = "ZW5jcnlwdGVk",
            createdTsIso = "2026-12-18T10:00:00Z"
        )
        val tampered = packet.copy(encryptedPayloadB64 = "dGFtcGVyZWQ=")
        val (accepted, _) = transport.acceptForRelay(tampered)
        assertFalse(accepted)
    }
}
