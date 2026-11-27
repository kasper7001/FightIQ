document.addEventListener("DOMContentLoaded", function () {

    function setupLeg(leg) {

        const fightSelect = leg.querySelector(
            'select[name$="-fight"]'
        );

        const fighterSelect = leg.querySelector(
            'select[name$="-fighter"]'
        );

        const marketSelect = leg.querySelector(
            'select[name$="-market"]'
        );

        const fighterField = leg.querySelector(".fighter-field");
        const methodField = leg.querySelector(".method-field");
        const distanceField = leg.querySelector(".distance-field");

        function setFieldVisible(field, visible) {
            field.style.display = visible ? "block" : "none";
            field.querySelector("select").disabled = !visible;
        }

        function updateMarketFields() {

            const market = marketSelect.value;

            setFieldVisible(
                fighterField,
                market === "MONEYLINE" || market === "METHOD"
            );

            setFieldVisible(
                methodField,
                market === "METHOD"
            );

            setFieldVisible(
                distanceField,
                market === "DISTANCE"
            );
        }

        function clearFighters(message) {

            fighterSelect.innerHTML = "";

            const option = document.createElement("option");

            option.value = "";
            option.textContent = message;

            fighterSelect.appendChild(option);
        }

        async function loadFighters() {

            const fightId = fightSelect.value;

            clearFighters("Loading fighters...");

            if (!fightId) {
                clearFighters("Select a fight first");
                return;
            }

            try {

                const response = await fetch(
                    `/api/fights/${fightId}/fighters/`,
                    {
                        credentials: "same-origin",
                    }
                );

                if (!response.ok) {
                    throw new Error("Could not load fighters.");
                }

                const data = await response.json();

                if (fightSelect.value !== fightId) {
                    return;
                }

                clearFighters("---------");

                data.fighters.forEach(function (fighter) {

                    const option = document.createElement("option");

                    option.value = fighter.id;
                    option.textContent = fighter.name;

                    fighterSelect.appendChild(option);
                });

            } catch (error) {

                if (fightSelect.value === fightId) {
                    clearFighters("Could not load fighters");
                }
            }
        }

        fightSelect.addEventListener(
            "change",
            loadFighters
        );

        marketSelect.addEventListener(
            "change",
            updateMarketFields
        );

        updateMarketFields();

        if (!fightSelect.value) {
            clearFighters("Select a fight first");
        }
    }

    document.querySelectorAll(".accumulator-leg")
        .forEach(setupLeg);

});