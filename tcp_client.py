import socket

HOST = "192.168.0.183"
PORT = 1234

with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
    print(f"Connecting to {HOST}:{PORT}...")
    s.connect((HOST, PORT))
    print("Connected!")

    while True:
        message = input("Enter message (or 'quit'): ")

        if message.lower() == "quit":
            break

        s.sendall(message.encode())

        data = s.recv(1024000)
        print("Received:", data.decode())