// Local MQTT broker for testing. Start it with: npm run broker
//   port 1883  the ESP32 connects here over Wi-Fi
//   port 9001  the digital twin page connects here (this PC only)
// There is no password, so use it on your own Wi-Fi or hotspot and stop it
// with Ctrl+C when you are done.
import net from 'node:net'
import http from 'node:http'
import os from 'node:os'
import { Aedes } from 'aedes'
import { WebSocketServer, createWebSocketStream } from 'ws'

const MQTT_PORT = 1883
const WEB_PORT = 9001

const broker = await Aedes.createBroker()
broker.on('client', (client) => console.log(`+ connected     ${client.id}`))
broker.on('clientDisconnect', (client) => console.log(`- disconnected  ${client.id}`))
broker.on('subscribe', (subscriptions, client) =>
  console.log(`  ${client.id} is listening to ${subscriptions.map((s) => s.topic).join(', ')}`))
broker.on('publish', (packet, client) => {
  if (client) console.log(`  ${client.id} -> ${packet.topic}  ${packet.payload}`)
})

function listen(server, port, host) {
  server.on('error', (error) => {
    console.error(error.code === 'EADDRINUSE'
      ? `Port ${port} is already in use. Is the broker already running in another terminal?`
      : error.message)
    process.exit(1)
  })
  return new Promise((resolve) => server.listen(port, host, resolve))
}

const webServer = http.createServer()
new WebSocketServer({ server: webServer }).on('connection', (socket, request) => {
  const stream = createWebSocketStream(socket)
  stream.on('error', () => {}) // a closed browser tab is not a problem
  broker.handle(stream, request)
})
await listen(net.createServer(broker.handle), MQTT_PORT, '0.0.0.0')
await listen(webServer, WEB_PORT, '127.0.0.1')

console.log('MQTT broker is running. Press Ctrl+C to stop it.\n')
console.log('Put this PC address in the ESP32 sketch as MQTT_HOST:')
for (const [name, addresses] of Object.entries(os.networkInterfaces())) {
  if (/vmware|virtualbox|vethernet|loopback/i.test(name)) continue
  for (const { family, internal, address } of addresses) {
    if (family === 'IPv4' && !internal && !address.startsWith('169.254.')) {
      console.log(`  ${address}   (${name})`)
    }
  }
}
console.log('')
