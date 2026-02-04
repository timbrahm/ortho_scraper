import json

PHYSICIAN_FILE = "/Users/noahbrahm/PycharmProjects/incirqle/output/2026-02-02_23-25-31/physicians/orthopedic_physicians.json"

OUTPUT_NAME = "npi_physicians.json"
OUTPUT_FILE = f"/Users/noahbrahm/PycharmProjects/incirqle/output/2026-02-02_23-25-31/physicians/{OUTPUT_NAME}"

def main():
    with open(PHYSICIAN_FILE) as physicians_file:
        loaded_physicians = json.load(physicians_file)

        npi_list = []
        for physician in loaded_physicians:
            if physician["npi_data"]:
                npi_list.append(physician)

        try:
            with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
                json.dump(npi_list, f, ensure_ascii=False, indent=4)
            print(f"Successfully dumped list to {OUTPUT_NAME}")
        except IOError as e:
            print(f"Error writing to file: {e}")

        print(len(npi_list))


    return 0


if __name__ == "__main__":
    main()